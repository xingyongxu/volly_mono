"""设备配置存储 — SQLite repository."""

from __future__ import annotations

import json
import os
import sqlite3

from config import DB_PATH, DEFAULT_TENANT_ID
from core.logger import get_logger
from models.device_config import DeviceConfig

logger = get_logger("device_store")


class DeviceStore:
    """设备配置管理器

    - 以 SQLite `devices` / `device_llm_routes` 为真实数据源
    - 返回给上层的仍然是 `DeviceConfig`，尽量保持调用侧兼容
    - 支持按 device_id / token / owner / tenant 查询
    """

    def __init__(self, db_path: str | None = None):
        path = db_path or DB_PATH
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        logger.info(f"DeviceStore initialized: {path}")

    def _fetch_device_row(
        self,
        *,
        device_id: str | None = None,
        token: str | None = None,
        tenant_id: str | None = None,
    ) -> sqlite3.Row | None:
        if device_id:
            sql = "SELECT * FROM devices WHERE device_id = ? AND is_active = 1"
            params: list[object] = [device_id]
            if tenant_id:
                sql += " AND tenant_id = ?"
                params.append(tenant_id)
            return self.conn.execute(sql, params).fetchone()
        if token:
            sql = "SELECT * FROM devices WHERE device_token = ? AND is_active = 1"
            params = [token]
            if tenant_id:
                sql += " AND tenant_id = ?"
                params.append(tenant_id)
            return self.conn.execute(sql, params).fetchone()
        return None

    def _fetch_llm_routes(self, tenant_id: str, device_id: str) -> dict | None:
        rows = self.conn.execute(
            """
            SELECT intent_name, provider, model, temperature, max_tokens
            FROM device_llm_routes
            WHERE tenant_id = ? AND device_id = ?
            ORDER BY intent_name
            """,
            (tenant_id, device_id),
        ).fetchall()
        if not rows:
            return None
        return {
            row["intent_name"]: {
                "provider": row["provider"],
                "model": row["model"],
                "temperature": row["temperature"],
                "max_tokens": row["max_tokens"],
            }
            for row in rows
        }

    def _row_to_device_config(self, row: sqlite3.Row) -> DeviceConfig:
        llm_routing = self._fetch_llm_routes(str(row["tenant_id"]), str(row["device_id"]))
        raw = {
            "tenant_id": row["tenant_id"],
            "device_id": row["device_id"],
            "device_name": row["device_name"] or "",
            "device_token": row["device_token"],
            "system_prompt": row["system_prompt"],
            "llm_config": {
                "provider": row["llm_provider"],
                "model": row["llm_model"],
                "temperature": row["llm_temperature"],
                "max_tokens": row["llm_max_tokens"],
            },
            "llm_routing": llm_routing,
            "tts_config": {
                "provider": row["tts_provider"],
                "voice_id": row["tts_voice_id"],
                "speed": row["tts_speed"],
            },
            "asr_config": {
                "provider": row["asr_provider"],
                "language": row["asr_language"],
            },
            "memory_config": {
                "max_turns": row["memory_max_turns"],
                "persist_interval_sec": row["memory_persist_interval_sec"],
            },
            "content_filter": {
                "enabled": bool(row["content_filter_enabled"]),
                "max_response_length": row["content_filter_max_response_length"],
                "block_keywords": json.loads(row["content_filter_block_keywords_json"] or "[]"),
            },
            "group": row["release_group"],
            "owner_user_id": row["owner_user_id"],
        }
        return DeviceConfig.model_validate(raw)

    def get_device(self, device_id: str) -> DeviceConfig | None:
        row = self._fetch_device_row(device_id=device_id)
        return self._row_to_device_config(row) if row else None

    def get_device_by_token(self, token: str) -> DeviceConfig | None:
        row = self._fetch_device_row(token=token)
        return self._row_to_device_config(row) if row else None

    @staticmethod
    def _merge_device_updates(
        current: DeviceConfig,
        updates: dict,
    ) -> DeviceConfig:
        payload = current.model_dump()
        for key, value in updates.items():
            if key in {"llm_config", "tts_config", "asr_config", "memory_config", "content_filter"}:
                if value is None:
                    raise ValueError(f"{key} cannot be null")
                payload[key] = {**payload[key], **value}
            elif key == "llm_routing":
                if value is None:
                    payload[key] = None
                else:
                    existing = payload.get("llm_routing") or {}
                    merged_routes = dict(existing)
                    for intent_name, route in value.items():
                        if route is None:
                            merged_routes[intent_name] = None
                            continue
                        current_route = merged_routes.get(intent_name) or {}
                        merged_routes[intent_name] = {**current_route, **route}
                    payload[key] = merged_routes
            else:
                payload[key] = value
        return DeviceConfig.model_validate(payload)

    def update_device_config(
        self,
        device_id: str,
        updates: dict,
        tenant_id: str | None = None,
    ) -> DeviceConfig | None:
        row = self._fetch_device_row(device_id=device_id, tenant_id=tenant_id)
        if row is None:
            return None
        if not updates:
            return self._row_to_device_config(row)

        current = self._row_to_device_config(row)
        validated = self._merge_device_updates(current, updates)

        self.conn.execute("BEGIN")
        try:
            self.conn.execute(
                """
                UPDATE devices
                SET device_name = ?,
                    release_group = ?,
                    is_active = ?,
                    system_prompt = ?,
                    llm_provider = ?,
                    llm_model = ?,
                    llm_temperature = ?,
                    llm_max_tokens = ?,
                    tts_provider = ?,
                    tts_voice_id = ?,
                    tts_speed = ?,
                    asr_provider = ?,
                    asr_language = ?,
                    memory_max_turns = ?,
                    memory_persist_interval_sec = ?,
                    content_filter_enabled = ?,
                    content_filter_max_response_length = ?,
                    content_filter_block_keywords_json = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE device_id = ? AND tenant_id = ?
                """,
                (
                    validated.device_name,
                    validated.group,
                    1,
                    validated.system_prompt,
                    validated.llm_config.provider,
                    validated.llm_config.model,
                    validated.llm_config.temperature,
                    validated.llm_config.max_tokens,
                    validated.tts_config.provider,
                    validated.tts_config.voice_id,
                    validated.tts_config.speed,
                    validated.asr_config.provider,
                    validated.asr_config.language,
                    validated.memory_config.max_turns,
                    validated.memory_config.persist_interval_sec,
                    1 if validated.content_filter.enabled else 0,
                    validated.content_filter.max_response_length,
                    json.dumps(validated.content_filter.block_keywords, ensure_ascii=False),
                    device_id,
                    validated.tenant_id,
                ),
            )

            if "llm_routing" in updates:
                self.conn.execute(
                    """
                    DELETE FROM device_llm_routes
                    WHERE tenant_id = ? AND device_id = ?
                    """,
                    (validated.tenant_id, device_id),
                )
                if validated.llm_routing is not None:
                    for intent_name, route in validated.llm_routing.model_dump(exclude_none=True).items():
                        self.conn.execute(
                            """
                            INSERT INTO device_llm_routes (
                                tenant_id, device_id, intent_name,
                                provider, model, temperature, max_tokens
                            )
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                validated.tenant_id,
                                device_id,
                                intent_name,
                                route["provider"],
                                route["model"],
                                route["temperature"],
                                route["max_tokens"],
                            ),
                        )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

        logger.info(
            f"Device config updated for {device_id}: fields={sorted(updates.keys())}"
        )
        return self.get_device(device_id)

    def update_token(self, device_id: str, new_token: str) -> bool:
        cursor = self.conn.execute(
            """
            UPDATE devices
            SET device_token = ?, updated_at = CURRENT_TIMESTAMP
            WHERE device_id = ?
            """,
            (new_token, device_id),
        )
        self.conn.commit()
        if cursor.rowcount > 0:
            logger.info(f"Token rotated for {device_id}")
        return cursor.rowcount > 0

    def set_owner(self, device_id: str, owner_user_id: str | None) -> DeviceConfig | None:
        cursor = self.conn.execute(
            """
            UPDATE devices
            SET owner_user_id = ?, updated_at = CURRENT_TIMESTAMP
            WHERE device_id = ?
            """,
            (owner_user_id, device_id),
        )
        self.conn.commit()
        if cursor.rowcount == 0:
            return None
        return self.get_device(device_id)

    def get_device_ids_by_owner(
        self,
        owner_user_id: str,
        tenant_id: str | None = None,
    ) -> list[str]:
        sql = "SELECT device_id FROM devices WHERE owner_user_id = ?"
        params: list[object] = [owner_user_id]
        if tenant_id:
            sql += " AND tenant_id = ?"
            params.append(tenant_id)
        sql += " ORDER BY device_id"
        rows = self.conn.execute(sql, params).fetchall()
        return [str(row["device_id"]) for row in rows]

    def list_device_configs(
        self,
        tenant_id: str | None = None,
        owner_user_id: str | None = None,
        release_group: str | None = None,
        is_active: bool | None = None,
    ) -> list[DeviceConfig]:
        sql = ["SELECT * FROM devices WHERE 1=1"]
        params: list[object] = []
        if tenant_id:
            sql.append("AND tenant_id = ?")
            params.append(tenant_id)
        if owner_user_id:
            sql.append("AND owner_user_id = ?")
            params.append(owner_user_id)
        if release_group:
            sql.append("AND release_group = ?")
            params.append(release_group)
        if is_active is not None:
            sql.append("AND is_active = ?")
            params.append(1 if is_active else 0)
        sql.append("ORDER BY device_id")
        rows = self.conn.execute(" ".join(sql), params).fetchall()
        return [self._row_to_device_config(row) for row in rows]

    def list_devices(self) -> list[dict]:
        return [
            {
                "tenant_id": config.tenant_id,
                "device_id": config.device_id,
                "device_name": config.device_name,
                "group": config.group,
                "llm_provider": config.llm_config.provider,
                "has_routing": config.llm_routing is not None,
                "owner_user_id": config.owner_user_id,
            }
            for config in self.list_device_configs(is_active=True)
        ]

    @property
    def active_count(self) -> int:
        row = self.conn.execute(
            "SELECT COUNT(*) FROM devices WHERE is_active = 1"
        ).fetchone()
        return int(row[0] or 0) if row else 0
