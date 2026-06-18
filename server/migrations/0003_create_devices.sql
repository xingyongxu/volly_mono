CREATE TABLE IF NOT EXISTS devices (
    device_id TEXT PRIMARY KEY,
    tenant_id TEXT NOT NULL,
    owner_user_id TEXT DEFAULT NULL,

    device_name TEXT NOT NULL DEFAULT '',
    device_token TEXT NOT NULL UNIQUE,
    release_group TEXT NOT NULL DEFAULT 'stable'
        CHECK (release_group IN ('canary', 'beta', 'stable')),
    is_active INTEGER NOT NULL DEFAULT 1
        CHECK (is_active IN (0, 1)),

    system_prompt TEXT NOT NULL,

    llm_provider TEXT NOT NULL,
    llm_model TEXT NOT NULL DEFAULT '',
    llm_temperature REAL NOT NULL DEFAULT 0.7,
    llm_max_tokens INTEGER NOT NULL DEFAULT 512,

    tts_provider TEXT NOT NULL,
    tts_voice_id TEXT NOT NULL DEFAULT 'zh_female_cancan_mars_bigtts',
    tts_speed REAL NOT NULL DEFAULT 1.0,

    asr_provider TEXT NOT NULL,
    asr_language TEXT NOT NULL DEFAULT 'zh',

    memory_max_turns INTEGER NOT NULL DEFAULT 20,
    memory_persist_interval_sec INTEGER NOT NULL DEFAULT 300,

    content_filter_enabled INTEGER NOT NULL DEFAULT 1
        CHECK (content_filter_enabled IN (0, 1)),
    content_filter_max_response_length INTEGER NOT NULL DEFAULT 200,
    content_filter_block_keywords_json TEXT NOT NULL DEFAULT '[]',

    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id),
    FOREIGN KEY (tenant_id, owner_user_id)
        REFERENCES app_users(tenant_id, user_id),

    UNIQUE (tenant_id, device_id)
);

CREATE INDEX IF NOT EXISTS idx_devices_tenant_id
ON devices (tenant_id);

CREATE INDEX IF NOT EXISTS idx_devices_owner_user_id
ON devices (owner_user_id);

CREATE INDEX IF NOT EXISTS idx_devices_release_group
ON devices (release_group);

CREATE INDEX IF NOT EXISTS idx_devices_is_active
ON devices (is_active);
