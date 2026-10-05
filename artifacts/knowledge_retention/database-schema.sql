CREATE INDEX knowledge_dep_source ON knowledge_dependencies(doc_id,source_version);

CREATE TABLE knowledge_cards (
                    knowledge_id TEXT PRIMARY KEY, current_version INTEGER NOT NULL,
                    current_status TEXT NOT NULL, owner_id TEXT NOT NULL, created_at TEXT NOT NULL);

CREATE TABLE knowledge_dependencies (
                    knowledge_id TEXT NOT NULL, version INTEGER NOT NULL,
                    doc_id TEXT NOT NULL, source_version TEXT NOT NULL, payload TEXT NOT NULL,
                    PRIMARY KEY(knowledge_id,version,doc_id,source_version));

CREATE TABLE knowledge_events (
                    event_id TEXT PRIMARY KEY, knowledge_id TEXT NOT NULL,
                    version INTEGER NOT NULL, actor_id TEXT NOT NULL, action TEXT NOT NULL,
                    created_at TEXT NOT NULL, payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);

CREATE TABLE knowledge_reads (
                    read_id TEXT PRIMARY KEY, knowledge_id TEXT NOT NULL, version INTEGER NOT NULL,
                    task_id TEXT NOT NULL, session_id TEXT NOT NULL, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);

CREATE TABLE knowledge_revisions (
                    knowledge_id TEXT NOT NULL REFERENCES knowledge_cards(knowledge_id),
                    version INTEGER NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL,
                    PRIMARY KEY(knowledge_id,version));

CREATE TABLE knowledge_usage (
                    usage_id TEXT PRIMARY KEY, read_id TEXT NOT NULL REFERENCES knowledge_reads(read_id),
                    created_at TEXT NOT NULL, payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);

CREATE TABLE source_change_events (
                    change_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                    payload TEXT NOT NULL, payload_sha256 TEXT NOT NULL);

CREATE TRIGGER knowledge_dependencies_no_delete BEFORE DELETE ON knowledge_dependencies BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_dependencies_no_update BEFORE UPDATE ON knowledge_dependencies BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_events_no_delete BEFORE DELETE ON knowledge_events BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_events_no_update BEFORE UPDATE ON knowledge_events BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_reads_no_delete BEFORE DELETE ON knowledge_reads BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_reads_no_update BEFORE UPDATE ON knowledge_reads BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_revisions_no_delete BEFORE DELETE ON knowledge_revisions BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_revisions_no_update BEFORE UPDATE ON knowledge_revisions BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_usage_no_delete BEFORE DELETE ON knowledge_usage BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER knowledge_usage_no_update BEFORE UPDATE ON knowledge_usage BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER source_change_events_no_delete BEFORE DELETE ON source_change_events BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;

CREATE TRIGGER source_change_events_no_update BEFORE UPDATE ON source_change_events BEGIN SELECT RAISE(ABORT,'Knowledge history is immutable'); END;