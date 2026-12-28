from alembic import op
from sqlalchemy import Column, Integer, String, ForeignKey, JSON, Boolean

revision='wemath_community_20261228'
down_revision='wemath_daily_20261227'
branch_labels=depends_on=None


def upgrade():
    op.create_table('community_posts',
        Column('id',Integer,primary_key=True),
        Column('kind',String(15),nullable=False,index=True),
        Column('state',String(15),nullable=False),
        Column('owner',Integer,ForeignKey('users.id',ondelete='CASCADE'),index=True),
        Column('role',String(15)),
        Column('asset',String(36),ForeignKey('cms_media_assets.id')),
        Column('data',JSON,nullable=False),
        Column('reply',String(4000),nullable=False),
        Column('version',Integer,nullable=False),
    )
    op.create_table('community_receipts',
        Column('ref',String(90),primary_key=True),
        Column('member',Integer,ForeignKey('users.id',ondelete='CASCADE'),primary_key=True),
        Column('role',String(15),primary_key=True),
        Column('attended',Boolean,nullable=False),
        Column('result',String(600),nullable=False),
        Column('version',Integer,nullable=False),
    )


def downgrade():
    op.drop_table('community_receipts')
    op.drop_table('community_posts')
