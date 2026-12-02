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
    # role is the source of truth; make the legacy flag agree before constraining
    # it. Only touch rows that differ so we don't rewrite the whole table.
    op.execute(
        'UPDATE "user" SET is_superuser = (role = \'admin\') '
        "WHERE is_superuser IS DISTINCT FROM (role = 'admin')"
    )
    # NOT VALID + VALIDATE: the ADD only takes a brief lock; the full scan runs
    # under a lock that doesn't block reads/writes.
    op.execute(
        'ALTER TABLE "user" ADD CONSTRAINT ck_user_superuser_matches_role '
        "CHECK (is_superuser = (role = 'admin')) NOT VALID"
    )
    op.execute('ALTER TABLE "user" VALIDATE CONSTRAINT ck_user_superuser_matches_role')


def downgrade():
    op.drop_constraint('ck_user_superuser_matches_role', 'user', type_='check')
