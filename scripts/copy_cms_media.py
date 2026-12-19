"""Copy existing inline CMS assets to the configured private bucket. Never erase original bytes."""
import argparse
from sqlalchemy import select, func
from fastapi import HTTPException
from app.core.config import settings
from app.db.database import SessionLocal
from app.cms.models import MediaAsset
from app.cms import storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--copy', action='store_true', help='Upload and verify missing files')
    args = parser.parse_args()
    if settings.CMS_STORAGE != 'supabase':
        raise SystemExit('Set CMS_STORAGE=supabase after configuring the private bucket.')
    with SessionLocal() as db:
        ids = db.scalars(select(MediaAsset.id).where(func.length(MediaAsset.data) > 0)).all()
        print(f'Inline assets: {len(ids)}')
        if not args.copy:
            return
        for uid in ids:
            asset = db.get(MediaAsset, uid)
            content = asset.data
            try:
                storage.store(asset, content)
            except HTTPException as error:
                # Retrying after a previous copy must not overwrite the object.
                if error.status_code != 503:
                    raise
            if storage.download(asset, 0, asset.size - 1) != content:
                raise SystemExit(f'Failed verification for {uid}')
            print(f'Verified {uid}')
            db.rollback()


if __name__ == '__main__':
    main()
