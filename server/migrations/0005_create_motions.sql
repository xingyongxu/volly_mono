CREATE TABLE IF NOT EXISTS motions (
    motion_id INTEGER PRIMARY KEY AUTOINCREMENT,
    tenant_id TEXT NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    keyframes_json TEXT NOT NULL DEFAULT '[]',
    created_by_user_id TEXT DEFAULT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (tenant_id) REFERENCES tenants(tenant_id),
    FOREIGN KEY (tenant_id, created_by_user_id)
        REFERENCES app_users(tenant_id, user_id),

    UNIQUE (tenant_id, motion_id),
    UNIQUE (tenant_id, name)
);

CREATE INDEX IF NOT EXISTS idx_motions_tenant_id
ON motions (tenant_id);
