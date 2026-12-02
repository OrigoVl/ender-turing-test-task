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


SYNC_FUNCTION = """
CREATE FUNCTION user_sync_superuser_role() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.is_superuser AND NEW.role = 'member' THEN
            NEW.role := 'admin';  -- legacy writer asked for a superuser
        ELSE
            NEW.is_superuser := (NEW.role = 'admin');
        END IF;
    ELSIF NEW.role IS DISTINCT FROM OLD.role THEN
        NEW.is_superuser := (NEW.role = 'admin');
    ELSIF NEW.is_superuser IS DISTINCT FROM OLD.is_superuser THEN
        -- legacy writer toggled the flag only
        NEW.role := CASE WHEN NEW.is_superuser THEN 'admin' ELSE 'member' END;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql
"""


def upgrade():
    userrole.create(op.get_bind(), checkfirst=True)
    # NOT NULL + constant server_default: metadata-only on PG 11+, no table
    # rewrite, so it is safe on a populated table.
    op.add_column(
        'user',
        sa.Column('role', userrole, server_default='member', nullable=False),
    )
    # Keep `is_superuser` and `role` consistent no matter who writes: during a
    # rolling deploy (or after a rollback) old code still writes only
    # `is_superuser`, new code writes `role` (and the mirror).
    op.execute(SYNC_FUNCTION)
    op.execute(
        'CREATE TRIGGER user_sync_superuser_role BEFORE INSERT OR UPDATE ON "user" '
        "FOR EACH ROW EXECUTE FUNCTION user_sync_superuser_role()"
    )
    # Backfill: existing superusers become admins. Everyone else stays
    # 'member' (the default); nobody becomes 'manager' automatically.
    op.execute('UPDATE "user" SET role = \'admin\' WHERE is_superuser')


def downgrade():
    # is_superuser is kept in sync by the trigger, so nothing to restore.
    op.execute('DROP TRIGGER user_sync_superuser_role ON "user"')
    op.execute("DROP FUNCTION user_sync_superuser_role()")
    op.drop_column('user', 'role')
    userrole.drop(op.get_bind(), checkfirst=True)
