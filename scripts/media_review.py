"""Dry run by default. Review external objects manually. Run offline for removals."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from uuid import UUID
from sqlalchemy import select, func, cast, Text, JSON, text
from app.db.database import SessionLocal
from app.db.base import Base
from app.cms.models import MediaAsset as Asset, PublishedMedia
from app.main import app as _app  # Register the same models as the server.
from app.cms.r2_video import PENDING


def sources():
    # Include even archived content, drafts, version history, banks and lesson snapshots.
    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if isinstance(column.type, JSON):
                yield column


def candidates(db, days=30, only=None):
    cutoff = datetime.now(timezone.utc)-timedelta(days=max(30, days))
    query = select(Asset,func.length(Asset.data)).where(
        Asset.created_at < cutoff, Asset.kind != PENDING,
        ~select(PublishedMedia.asset_id).where(PublishedMedia.asset_id == Asset.id).exists())
    if only:
        query=query.where(Asset.id==only)
    for asset, length in db.execute(query):
        if any(db.scalar(select(1).select_from(column.table).where(
                cast(column,Text).ilike('%'+asset.id+'%')).limit(1)) is not None for column in sources()):
            continue
        yield asset, length == asset.size and length > 2


def remove_inline(db, uid, folder):
    # Do not race authors or history writes. Refuse if locks are unavailable.
    if db.get_bind().dialect.name != 'postgresql':
        raise SystemExit('Cleanup requires PostgreSQL')
    tables = {c.table for c in sources()} | {Asset.__table__, PublishedMedia.__table__}
    for table in sorted(tables,key=lambda t:t.fullname):
        name=db.get_bind().dialect.identifier_preparer.format_table(table)
        db.execute(text(f'LOCK TABLE {name} IN SHARE ROW EXCLUSIVE MODE NOWAIT'))
    item=next(candidates(db, only=uid), None)
    if not item or not item[1]:
        raise SystemExit('Not eligible for inline cleanup')
    asset=item[0]
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    with (folder/(uid+'.bin')).open('xb') as f:
        f.write(asset.data)
    with (folder/(uid+'.json')).open('x',encoding='utf-8') as f:
        json.dump({c.name:getattr(asset,c.name) for c in Asset.__table__.columns if c.name!='data'},
                  f,default=str,ensure_ascii=False)
    db.delete(asset)
    db.commit()


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--remove-inline',type=UUID)
    parser.add_argument('--backup-dir',type=Path)
    args=parser.parse_args()
    with SessionLocal() as db:
        if args.remove_inline:
            if not args.backup_dir or not args.backup_dir.is_absolute() or args.backup_dir.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
                parser.error('Use an absolute private backup directory outside the repository')
            remove_inline(db,str(args.remove_inline),args.backup_dir)
        else:
            for asset,inline in candidates(db):
                print(asset.id,asset.kind,asset.size,'inline' if inline else 'external-review')
