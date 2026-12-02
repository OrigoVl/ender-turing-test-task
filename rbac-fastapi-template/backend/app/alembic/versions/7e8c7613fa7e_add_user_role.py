"""add user role

Revision ID: 7e8c7613fa7e
Revises: fe56fa70289e
Create Date: 2026-12-02 17:33:55.661552

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision = '7e8c7613fa7e'
down_revision = 'fe56fa70289e'
branch_labels = None
depends_on = None

# create_type=False: the type is created/dropped explicitly below so that
# upgrade and downgrade are symmetric.
userrole = postgresql.ENUM(
    'admin', 'manager', 'member', name='userrole', create_type=False
)


def upgrade():
    userrole.create(op.get_bind(), checkfirst=True)
    # NOT NULL + constant server_default: metadata-only on PG 11+, no table
    # rewrite, so it is safe on a populated table.
    op.add_column(
        'user',
        sa.Column('role', userrole, server_default='member', nullable=False),
    )
    # Backfill: existing superusers become admins. Everyone else stays
    # 'member' (the default); nobody becomes 'manager' automatically.
    op.execute('UPDATE "user" SET role = \'admin\' WHERE is_superuser')


def downgrade():
    # is_superuser is untouched by this migration, so nothing to restore.
    op.drop_column('user', 'role')
    userrole.drop(op.get_bind(), checkfirst=True)
