"""add superuser matches role check

Revision ID: c7149995bea4
Revises: 7e8c7613fa7e
Create Date: 2026-12-02 17:49:19.760106

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes


# revision identifiers, used by Alembic.
revision = 'c7149995bea4'
down_revision = '7e8c7613fa7e'
branch_labels = None
depends_on = None


def upgrade():
    # role is the source of truth; make the legacy flag agree before constraining it.
    op.execute('UPDATE "user" SET is_superuser = (role = \'admin\')')
    op.create_check_constraint(
        'ck_user_superuser_matches_role',
        'user',
        "is_superuser = (role = 'admin')",
    )


def downgrade():
    op.drop_constraint('ck_user_superuser_matches_role', 'user', type_='check')
