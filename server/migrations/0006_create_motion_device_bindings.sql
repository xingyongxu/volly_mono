CREATE TABLE IF NOT EXISTS motion_device_bindings (
    tenant_id TEXT NOT NULL,
    motion_id INTEGER NOT NULL,
    device_id TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (tenant_id, motion_id, device_id),
    FOREIGN KEY (tenant_id, motion_id)
        REFERENCES motions(tenant_id, motion_id)
        ON DELETE CASCADE,
    FOREIGN KEY (tenant_id, device_id)
        REFERENCES devices(tenant_id, device_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_motion_device_bindings_device
ON motion_device_bindings (tenant_id, device_id);
