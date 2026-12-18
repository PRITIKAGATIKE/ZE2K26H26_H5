-- Initial schema for H5 Patient-ASHA Communication Platform
-- Compatible with SQLite and PostgreSQL (via SQLAlchemy DDL + explicit indexes)

CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(32) PRIMARY KEY,
    applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS asha_workers (
    asha_id VARCHAR(32) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    villages_csv VARCHAR(256) NOT NULL DEFAULT '',
    passcode_hash VARCHAR(256) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS patients (
    patient_id VARCHAR(48) PRIMARY KEY,
    name VARCHAR(120) NOT NULL,
    village VARCHAR(120) NOT NULL,
    preferred_language VARCHAR(48) NOT NULL DEFAULT 'hi-Latn',
    contact_info VARCHAR(120),
    passcode_hash VARCHAR(256) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_patients_village ON patients(village);

CREATE TABLE IF NOT EXISTS patient_asha_assignments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id VARCHAR(48) NOT NULL UNIQUE REFERENCES patients(patient_id) ON DELETE CASCADE,
    asha_id VARCHAR(32) NOT NULL REFERENCES asha_workers(asha_id) ON DELETE CASCADE,
    assigned_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    active BOOLEAN NOT NULL DEFAULT TRUE
);
CREATE INDEX IF NOT EXISTS ix_assignments_asha ON patient_asha_assignments(asha_id);

CREATE TABLE IF NOT EXISTS conversations (
    conversation_id VARCHAR(64) PRIMARY KEY,
    patient_id VARCHAR(48) NOT NULL UNIQUE REFERENCES patients(patient_id) ON DELETE CASCADE,
    asha_id VARCHAR(32) NOT NULL REFERENCES asha_workers(asha_id) ON DELETE CASCADE,
    priority VARCHAR(16) NOT NULL DEFAULT 'normal',
    last_message_at TIMESTAMP,
    last_sync_at TIMESTAMP,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_conversations_asha ON conversations(asha_id);
CREATE INDEX IF NOT EXISTS ix_conversations_priority ON conversations(priority);

CREATE TABLE IF NOT EXISTS messages (
    message_id VARCHAR(64) PRIMARY KEY,
    conversation_id VARCHAR(64) NOT NULL REFERENCES conversations(conversation_id) ON DELETE CASCADE,
    sender_id VARCHAR(48) NOT NULL,
    sender_role VARCHAR(16) NOT NULL,
    receiver_id VARCHAR(48) NOT NULL,
    receiver_role VARCHAR(16) NOT NULL,
    message_type VARCHAR(32) NOT NULL,
    content_encrypted TEXT NOT NULL,
    content_hmac VARCHAR(128) NOT NULL,
    attachment_meta_json TEXT,
    priority VARCHAR(16) NOT NULL DEFAULT 'normal',
    delivery_status VARCHAR(32) NOT NULL DEFAULT 'received_by_server',
    sync_status VARCHAR(32) NOT NULL DEFAULT 'synced',
    ai_generated BOOLEAN NOT NULL DEFAULT FALSE,
    escalate BOOLEAN NOT NULL DEFAULT FALSE,
    refused BOOLEAN NOT NULL DEFAULT FALSE,
    cited_section_ids_json TEXT NOT NULL DEFAULT '[]',
    requires_human BOOLEAN NOT NULL DEFAULT FALSE,
    client_timestamp TIMESTAMP NOT NULL,
    server_timestamp TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_messages_conv_server_ts ON messages(conversation_id, server_timestamp);
CREATE INDEX IF NOT EXISTS ix_messages_sender ON messages(sender_id);
CREATE INDEX IF NOT EXISTS ix_messages_receiver_status ON messages(receiver_id, delivery_status);

CREATE TABLE IF NOT EXISTS message_acknowledgements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id VARCHAR(64) NOT NULL REFERENCES messages(message_id) ON DELETE CASCADE,
    recipient_id VARCHAR(48) NOT NULL,
    status VARCHAR(32) NOT NULL,
    acknowledged_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE UNIQUE INDEX IF NOT EXISTS ix_ack_msg_status ON message_acknowledgements(message_id, status);

CREATE TABLE IF NOT EXISTS device_registrations (
    device_id VARCHAR(80) PRIMARY KEY,
    user_id VARCHAR(48) NOT NULL,
    user_role VARCHAR(16) NOT NULL,
    platform VARCHAR(32) NOT NULL DEFAULT 'android',
    app_version VARCHAR(32) NOT NULL DEFAULT '1.0.0',
    last_seen_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_device_user ON device_registrations(user_id);

CREATE TABLE IF NOT EXISTS sync_records (
    sync_id VARCHAR(64) PRIMARY KEY,
    user_id VARCHAR(48) NOT NULL,
    device_id VARCHAR(80),
    batch_size INTEGER NOT NULL DEFAULT 0,
    uploaded_count INTEGER NOT NULL DEFAULT 0,
    downloaded_count INTEGER NOT NULL DEFAULT 0,
    synced_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_sync_user_ts ON sync_records(user_id, synced_at);

CREATE TABLE IF NOT EXISTS revoked_tokens (
    jti VARCHAR(64) PRIMARY KEY,
    expires_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id VARCHAR(48) NOT NULL,
    actor_role VARCHAR(16) NOT NULL,
    action VARCHAR(64) NOT NULL,
    target_type VARCHAR(32) NOT NULL,
    target_id VARCHAR(64) NOT NULL,
    detail TEXT,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS ix_audit_actor_ts ON audit_logs(actor_id, created_at);
