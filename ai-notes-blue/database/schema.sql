CREATE TABLE IF NOT EXISTS notes (
    id BIGSERIAL PRIMARY KEY,
    title TEXT,
    content TEXT DEFAULT '',
    content_format TEXT DEFAULT 'plain',
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS organizations (
    id BIGSERIAL PRIMARY KEY,
    name TEXT NOT NULL,
    sharing_policy JSONB NOT NULL DEFAULT '{"director":["director","supervisor","employee"],"supervisor":["director","supervisor","employee"],"employee":["director","supervisor","employee"]}'::JSONB,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE organizations ALTER COLUMN sharing_policy SET DEFAULT
    '{"director":["director","supervisor","employee"],"supervisor":["director","supervisor","employee"],"employee":["director","supervisor","employee"]}'::JSONB;
UPDATE organizations SET sharing_policy =
    '{"director":["director","supervisor","employee"],"supervisor":["director","supervisor","employee"],"employee":["director","supervisor","employee"]}'::JSONB
WHERE sharing_policy =
    '{"director":["director","supervisor"],"supervisor":["supervisor","employee"],"employee":["employee"]}'::JSONB;

CREATE TABLE IF NOT EXISTS departments (
    id BIGSERIAL PRIMARY KEY,
    organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (organization_id, name),
    UNIQUE (id, organization_id)
);

CREATE TABLE IF NOT EXISTS users (
    id BIGSERIAL PRIMARY KEY,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('director', 'supervisor', 'employee')),
    organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE RESTRICT,
    department_id BIGINT,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (department_id, organization_id)
        REFERENCES departments(id, organization_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash CHAR(64) PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_hash CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS login_attempts (
    attempt_key CHAR(64) NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_invites (
    token_hash CHAR(64) PRIMARY KEY,
    organization_id BIGINT NOT NULL REFERENCES organizations(id) ON DELETE CASCADE,
    department_id BIGINT,
    role TEXT NOT NULL CHECK (role IN ('director', 'supervisor', 'employee')),
    created_by_user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ,
    FOREIGN KEY (department_id, organization_id)
        REFERENCES departments(id, organization_id) ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS assistant_note_proposals (
    id UUID PRIMARY KEY,
    user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    action TEXT NOT NULL CHECK (action IN ('create_note', 'update_note', 'delete_note')),
    arguments JSONB NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL,
    consumed_at TIMESTAMPTZ
);

CREATE TABLE IF NOT EXISTS llm_outputs (
    id BIGSERIAL PRIMARY KEY,
    prompt TEXT NOT NULL,
    output_text TEXT NOT NULL,
    provider VARCHAR(32) NOT NULL,
    model VARCHAR(200),
    parameters_json JSONB NOT NULL DEFAULT '{}'::JSONB,
    sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    duration_ms BIGINT,
    origin_id BIGINT
);

ALTER TABLE llm_outputs
    ADD COLUMN IF NOT EXISTS duration_ms BIGINT,
    ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id) ON DELETE SET NULL;

ALTER TABLE notes
    ADD COLUMN IF NOT EXISTS source_output_id BIGINT,
    ADD COLUMN IF NOT EXISTS created_by_user_id BIGINT,
    ADD COLUMN IF NOT EXISTS organization_id BIGINT,
    ADD COLUMN IF NOT EXISTS department_id BIGINT;

CREATE TABLE IF NOT EXISTS note_access_roles (
    note_id BIGINT NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('director', 'supervisor', 'employee')),
    PRIMARY KEY (note_id, role)
);

CREATE TABLE IF NOT EXISTS user_management_permissions (
    user_id BIGINT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    can_manage_users BOOLEAN NOT NULL DEFAULT FALSE,
    can_manage_sharing_policy BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE INDEX IF NOT EXISTS users_org_role_idx
    ON users (organization_id, role);

CREATE INDEX IF NOT EXISTS users_department_idx
    ON users (department_id);

CREATE INDEX IF NOT EXISTS notes_owner_org_idx
    ON notes (created_by_user_id, organization_id);

CREATE INDEX IF NOT EXISTS note_access_roles_role_idx
    ON note_access_roles (role, note_id);

CREATE INDEX IF NOT EXISTS auth_sessions_user_expires_idx
    ON auth_sessions (user_id, expires_at);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'notes_owner_user_fkey') THEN
        ALTER TABLE notes ADD CONSTRAINT notes_owner_user_fkey
            FOREIGN KEY (created_by_user_id) REFERENCES users(id) ON DELETE RESTRICT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'notes_organization_fkey') THEN
        ALTER TABLE notes ADD CONSTRAINT notes_organization_fkey
            FOREIGN KEY (organization_id) REFERENCES organizations(id) ON DELETE RESTRICT;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'notes_department_org_fkey') THEN
        ALTER TABLE notes ADD CONSTRAINT notes_department_org_fkey
            FOREIGN KEY (department_id, organization_id)
            REFERENCES departments(id, organization_id) ON DELETE RESTRICT;
    END IF;
END;
$$;

CREATE TABLE IF NOT EXISTS saved_searches (
    id BIGSERIAL PRIMARY KEY,
    name TEXT,
    filter_json JSONB,
    source_output_id BIGINT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

ALTER TABLE saved_searches
    ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id) ON DELETE SET NULL;

CREATE TABLE IF NOT EXISTS ai_search_filter_previews (
    id UUID PRIMARY KEY,
    source_output_id BIGINT NOT NULL
        REFERENCES llm_outputs(id) ON DELETE CASCADE,
    source_output_sha256 CHAR(64) NOT NULL,
    filter_json JSONB NOT NULL,
    filter_sha256 CHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    consumed_at TIMESTAMPTZ
);

ALTER TABLE ai_search_filter_previews
    ADD COLUMN IF NOT EXISTS user_id BIGINT REFERENCES users(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS saved_searches_user_created_idx
    ON saved_searches (user_id, created_at DESC);

ALTER TABLE saved_searches
    ADD COLUMN IF NOT EXISTS source_preview_id UUID,
    ADD COLUMN IF NOT EXISTS filter_sha256 CHAR(64);

ALTER TABLE saved_searches
    DROP CONSTRAINT IF EXISTS saved_searches_source_output_id_fkey;

ALTER TABLE saved_searches
    ADD CONSTRAINT saved_searches_source_output_id_fkey
    FOREIGN KEY (source_output_id)
    REFERENCES llm_outputs(id)
    ON DELETE RESTRICT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'saved_searches_source_preview_id_fkey'
    ) THEN
        ALTER TABLE saved_searches
            ADD CONSTRAINT saved_searches_source_preview_id_fkey
            FOREIGN KEY (source_preview_id)
            REFERENCES ai_search_filter_previews(id)
            ON DELETE RESTRICT;
    END IF;
END;
$$;

CREATE INDEX IF NOT EXISTS notes_updated_at_idx
    ON notes (updated_at DESC);

CREATE INDEX IF NOT EXISTS llm_outputs_created_at_idx
    ON llm_outputs (created_at DESC);

CREATE INDEX IF NOT EXISTS llm_outputs_user_created_idx
    ON llm_outputs (user_id, created_at DESC);

CREATE INDEX IF NOT EXISTS notes_source_output_id_idx
    ON notes (source_output_id);

CREATE INDEX IF NOT EXISTS saved_searches_created_at_idx
    ON saved_searches (created_at DESC);

CREATE INDEX IF NOT EXISTS saved_searches_source_output_id_idx
    ON saved_searches (source_output_id);

CREATE INDEX IF NOT EXISTS saved_searches_source_preview_id_idx
    ON saved_searches (source_preview_id);

CREATE INDEX IF NOT EXISTS ai_search_filter_previews_source_output_id_idx
    ON ai_search_filter_previews (source_output_id);

CREATE OR REPLACE FUNCTION ai_notes_set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = CURRENT_TIMESTAMP;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS notes_set_updated_at ON notes;

CREATE TRIGGER notes_set_updated_at
BEFORE UPDATE ON notes
FOR EACH ROW
EXECUTE FUNCTION ai_notes_set_updated_at();

-- Payload-free links to the independent LLMShield audit. No raw model content.
CREATE TABLE IF NOT EXISTS security_decision_links (
    decision_id UUID PRIMARY KEY,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    correlation_id UUID NOT NULL,
    user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
    request_path TEXT NOT NULL,
    guard TEXT NOT NULL,
    status TEXT NOT NULL,
    rule TEXT NOT NULL,
    input_sha256 TEXT NOT NULL,
    latency_ms DOUBLE PRECISION NOT NULL,
    resource_kind TEXT,
    resource_id BIGINT,
    source_output_id BIGINT REFERENCES llm_outputs(id) ON DELETE SET NULL,
    source_output_sha256 TEXT
);
CREATE INDEX IF NOT EXISTS security_decision_links_correlation_idx ON security_decision_links(correlation_id);

-- Granular read/write permissions per role
ALTER TABLE note_access_roles
    ADD COLUMN IF NOT EXISTS permission TEXT NOT NULL DEFAULT 'read'
    CHECK (permission IN ('read', 'write'));
