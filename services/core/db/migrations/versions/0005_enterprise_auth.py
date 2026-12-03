"""Enterprise auth, organizations, refresh sessions and role profiles (CR17)."""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE organizations (
          id text PRIMARY KEY,
          name text NOT NULL,
          slug text NOT NULL UNIQUE,
          allowed_domains jsonb NOT NULL DEFAULT '[]'::jsonb,
          status text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
          created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("""
        INSERT INTO organizations (id, name, slug, allowed_domains, status)
        VALUES ('ORG-DEFAULT', 'CoolServ', 'coolserv', '[]'::jsonb, 'active')
        ON CONFLICT (id) DO NOTHING
    """)

    op.execute(
        "ALTER TABLE users "
        "ADD COLUMN org_id text NOT NULL DEFAULT 'ORG-DEFAULT' REFERENCES organizations(id), "
        "ADD COLUMN email text, "
        "ADD COLUMN phone text, "
        "ADD COLUMN status text NOT NULL DEFAULT 'active' "
        "CHECK (status IN ('invited', 'active', 'disabled')), "
        "ADD COLUMN invited_by text REFERENCES users(id), "
        "ADD COLUMN created_at timestamptz NOT NULL DEFAULT now(), "
        "ADD COLUMN last_login_at timestamptz"
    )
    op.execute(
        "CREATE UNIQUE INDEX uq_users_email_lower "
        "ON users (lower(email)) WHERE email IS NOT NULL"
    )

    op.execute("""
        CREATE TABLE auth_identities (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          provider text NOT NULL CHECK (provider IN ('google', 'demo')),
          provider_sub text NOT NULL,
          email_verified boolean NOT NULL DEFAULT false,
          created_at timestamptz NOT NULL DEFAULT now(),
          UNIQUE (provider, provider_sub)
        )
    """)
    op.execute("CREATE INDEX idx_auth_identities_user ON auth_identities (user_id)")

    op.execute("""
        CREATE TABLE refresh_sessions (
          id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id text NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          token_hash text NOT NULL UNIQUE,
          expires_at timestamptz NOT NULL,
          revoked_at timestamptz,
          created_at timestamptz NOT NULL DEFAULT now()
        )
    """)
    op.execute("CREATE INDEX idx_refresh_sessions_user ON refresh_sessions (user_id)")

    op.execute("""
        CREATE TABLE technician_profiles (
          user_id text PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          van_warehouse_id text REFERENCES warehouses(id),
          depot_warehouse_id text REFERENCES warehouses(id),
          preferred_language text NOT NULL DEFAULT 'hi-en',
          default_tech_cap_paise bigint NOT NULL DEFAULT 300000
            CHECK (default_tech_cap_paise >= 0),
          employee_code text,
          territory text
        )
    """)

    op.execute("""
        CREATE TABLE manager_profiles (
          user_id text PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          approval_limit_paise bigint
            CHECK (approval_limit_paise IS NULL OR approval_limit_paise >= 0),
          region text,
          notify_email boolean NOT NULL DEFAULT true
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS manager_profiles")
    op.execute("DROP TABLE IF EXISTS technician_profiles")
    op.execute("DROP TABLE IF EXISTS refresh_sessions")
    op.execute("DROP TABLE IF EXISTS auth_identities")
    op.execute("DROP INDEX IF EXISTS uq_users_email_lower")
    op.execute(
        "ALTER TABLE users "
        "DROP COLUMN IF EXISTS last_login_at, "
        "DROP COLUMN IF EXISTS created_at, "
        "DROP COLUMN IF EXISTS invited_by, "
        "DROP COLUMN IF EXISTS status, "
        "DROP COLUMN IF EXISTS phone, "
        "DROP COLUMN IF EXISTS email, "
        "DROP COLUMN IF EXISTS org_id"
    )
    op.execute("DROP TABLE IF EXISTS organizations")
