"""SQLite migration runner + legacy data bootstrap."""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from pathlib import Path

from config import (
    APP_USERS_PATH,
    DB_PATH,
    DEFAULT_TENANT_ID,
    DEFAULT_TENANT_NAME,
    DEFAULT_TENANT_SLUG,
    DEVICES_DIR,
    MIGRATIONS_DIR,
)
from core.logger import get_logger

logger = get_logger("db_migrations")

_DEFAULT_TENANT = {
    "tenant_id": DEFAULT_TENANT_ID,
    "tenant_name": DEFAULT_TENANT_NAME,
    "tenant_slug": DEFAULT_TENANT_SLUG,
}


def run_migrations(
    db_path: str | None = None,
    migrations_dir: str | None = None,
    devices_dir: str | None = None,
    app_users_path: str | None = None,
) -> None:
    """Run SQL migrations and bootstrap legacy data into the new schema."""
    path = db_path or DB_PATH
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")

    try:
        _ensure_schema_migrations_table(conn)
        _prepare_legacy_motions_schema(conn)
        _apply_sql_migrations(conn, Path(migrations_dir or MIGRATIONS_DIR))
        _bootstrap_default_tenant(conn)
        _import_app_users_json(conn, Path(app_users_path or APP_USERS_PATH))
        _import_devices_json(conn, Path(devices_dir or DEVICES_DIR))
        _migrate_legacy_motions_data(conn)
        _migrate_legacy_history(conn)
    finally:
        conn.close()


def _ensure_schema_migrations_table(conn: sqlite3.Connection) -> None:
    conn.execute("""
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename TEXT PRIMARY KEY,
            applied_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()


def _applied_migrations(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT filename FROM schema_migrations").fetchall()
    return {str(row[0]) for row in rows}


def _apply_sql_migrations(conn: sqlite3.Connection, migrations_path: Path) -> None:
    if not migrations_path.exists():
        logger.warning(f"Migrations dir not found: {migrations_path}")
        return

    applied = _applied_migrations(conn)
    for path in sorted(migrations_path.glob("*.sql")):
        if path.name in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        conn.executescript(sql)
        conn.execute(
            "INSERT INTO schema_migrations (filename) VALUES (?)",
            (path.name,),
        )
        conn.commit()
        logger.info(f"Applied migration: {path.name}")


def _bootstrap_default_tenant(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT OR IGNORE INTO tenants (tenant_id, tenant_name, tenant_slug)
        VALUES (?, ?, ?)
        """,
        (
            _DEFAULT_TENANT["tenant_id"],
            _DEFAULT_TENANT["tenant_name"],
            _DEFAULT_TENANT["tenant_slug"],
        ),
    )
    conn.commit()


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set[str]:
    if not _table_exists(conn, table_name):
        return set()
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    return {str(row[1]) for row in rows}


def _exec_named_migration(conn: sqlite3.Connection, migrations_path: Path, filename: str) -> None:
    path = migrations_path / filename
    sql = path.read_text(encoding="utf-8")
    conn.executescript(sql)
    conn.commit()


def _prepare_legacy_motions_schema(conn: sqlite3.Connection) -> None:
    motion_columns = _table_columns(conn, "motions")
    if not motion_columns or "tenant_id" in motion_columns:
        return

    logger.info("Detected legacy motions schema, migrating to tenant-aware tables")

    if _table_exists(conn, "motion_device_bindings"):
        conn.execute("ALTER TABLE motion_device_bindings RENAME TO motion_device_bindings_legacy")
    conn.execute("ALTER TABLE motions RENAME TO motions_legacy")
    conn.commit()


def _migrate_legacy_motions_data(conn: sqlite3.Connection) -> None:
    if not _table_exists(conn, "motions_legacy"):
        return

    conn.execute(
        """
        INSERT INTO motions (
            tenant_id, motion_id, name, description, keyframes_json, created_at, updated_at
        )
        SELECT ?, id, name, description, keyframes, created_at, updated_at
        FROM motions_legacy
        """,
        (DEFAULT_TENANT_ID,),
    )

    if _table_exists(conn, "motion_device_bindings_legacy"):
        conn.execute(
            """
            INSERT OR IGNORE INTO motion_device_bindings (
                tenant_id, motion_id, device_id, created_at
            )
            SELECT ?, motion_id, device_id, created_at
            FROM motion_device_bindings_legacy
            """,
            (DEFAULT_TENANT_ID,),
        )
    conn.commit()


def _import_app_users_json(conn: sqlite3.Connection, app_users_file: Path) -> None:
    if not _table_exists(conn, "app_users"):
        return

    existing = conn.execute("SELECT COUNT(*) FROM app_users").fetchone()[0]
    if existing or not app_users_file.exists():
        return

    raw = json.loads(app_users_file.read_text(encoding="utf-8"))
    users = raw.get("users", []) if isinstance(raw, dict) else raw
    if not isinstance(users, list):
        raise RuntimeError("App users config must be a list or dict with users")

    columns = _table_columns(conn, "app_users")
    for item in users:
        if not isinstance(item, dict):
            continue
        if "wechat_openid" in columns:
            conn.execute(
                """
                INSERT OR IGNORE INTO app_users (
                    user_id, tenant_id, username, password_hash, display_name, role, wechat_openid
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(item.get("user_id", "")).strip(),
                    DEFAULT_TENANT_ID,
                    str(item.get("username", "")).strip(),
                    str(item.get("password_hash", "")).strip(),
                    str(item.get("display_name", "")).strip(),
                    str(item.get("role", "user")).strip() or "user",
                    item.get("wechat_openid"),
                ),
            )
        else:
            conn.execute(
                """
                INSERT OR IGNORE INTO app_users (
                    user_id, tenant_id, username, password_hash, display_name, role
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    str(item.get("user_id", "")).strip(),
                    DEFAULT_TENANT_ID,
                    str(item.get("username", "")).strip(),
                    str(item.get("password_hash", "")).strip(),
                    str(item.get("display_name", "")).strip(),
                    str(item.get("role", "user")).strip() or "user",
                ),
            )
    conn.commit()


def _import_devices_json(conn: sqlite3.Connection, devices_path: Path) -> None:
    if not _table_exists(conn, "devices"):
        return

    existing = conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0]
    if existing or not devices_path.exists():
        return

    for json_file in sorted(devices_path.glob("*.json")):
        raw = json.loads(json_file.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            continue
        device_id = str(raw.get("device_id", "")).strip()
        device_token = str(raw.get("device_token", "")).strip()
        if not device_id or not device_token:
            continue

        llm_config = raw.get("llm_config") or {}
        tts_config = raw.get("tts_config") or {}
        asr_config = raw.get("asr_config") or {}
        memory_config = raw.get("memory_config") or {}
        content_filter = raw.get("content_filter") or {}

        conn.execute(
            """
            INSERT OR IGNORE INTO devices (
                device_id, tenant_id, owner_user_id, device_name, device_token,
                release_group, system_prompt,
                llm_provider, llm_model, llm_temperature, llm_max_tokens,
                tts_provider, tts_voice_id, tts_speed,
                asr_provider, asr_language,
                memory_max_turns, memory_persist_interval_sec,
                content_filter_enabled, content_filter_max_response_length,
                content_filter_block_keywords_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                device_id,
                str(raw.get("tenant_id", DEFAULT_TENANT_ID)).strip() or DEFAULT_TENANT_ID,
                raw.get("owner_user_id"),
                str(raw.get("device_name", "")).strip(),
                device_token,
                str(raw.get("group", "stable")).strip() or "stable",
                str(raw.get("system_prompt", "")),
                str(llm_config.get("provider", "")),
                str(llm_config.get("model", "")),
                float(llm_config.get("temperature", 0.7)),
                int(llm_config.get("max_tokens", 512)),
                str(tts_config.get("provider", "")),
                str(tts_config.get("voice_id", "zh_female_cancan_mars_bigtts")),
                float(tts_config.get("speed", 1.0)),
                str(asr_config.get("provider", "")),
                str(asr_config.get("language", "zh")),
                int(memory_config.get("max_turns", 20)),
                int(memory_config.get("persist_interval_sec", 300)),
                1 if content_filter.get("enabled", True) else 0,
                int(content_filter.get("max_response_length", 200)),
                json.dumps(content_filter.get("block_keywords", []), ensure_ascii=False),
            ),
        )

        llm_routing = raw.get("llm_routing") or {}
        if isinstance(llm_routing, dict):
            for intent_name, route in llm_routing.items():
                if not isinstance(route, dict):
                    continue
                conn.execute(
                    """
                    INSERT OR REPLACE INTO device_llm_routes (
                        tenant_id, device_id, intent_name,
                        provider, model, temperature, max_tokens
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(raw.get("tenant_id", DEFAULT_TENANT_ID)).strip() or DEFAULT_TENANT_ID,
                        device_id,
                        intent_name,
                        str(route.get("provider", "")),
                        str(route.get("model", "")),
                        float(route.get("temperature", 0.7)),
                        int(route.get("max_tokens", 512)),
                    ),
                )
    conn.commit()


def _migrate_legacy_history(conn: sqlite3.Connection) -> None:
    history_columns = _table_columns(conn, "history")
    if not history_columns:
        return

    rows = conn.execute(
        """
        SELECT device_id, MIN(created_at) AS started_at, MAX(created_at) AS ended_at
        FROM history
        GROUP BY device_id
        """
    ).fetchall()

    for row in rows:
        device_id = str(row["device_id"])
        tenant_row = conn.execute(
            "SELECT tenant_id FROM devices WHERE device_id = ?",
            (device_id,),
        ).fetchone()
        tenant_id = str(tenant_row["tenant_id"]) if tenant_row else DEFAULT_TENANT_ID
        conversation_id = f"legacy-{device_id}"
        exists = conn.execute(
            "SELECT 1 FROM conversations WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if exists:
            continue

        conn.execute(
            """
            INSERT INTO conversations (
                conversation_id, tenant_id, device_id, source, status, started_at, ended_at
            )
            VALUES (?, ?, ?, 'system', 'closed', ?, ?)
            """,
            (conversation_id, tenant_id, device_id, row["started_at"], row["ended_at"]),
        )
        conn.execute(
            """
            INSERT INTO conversation_messages (
                tenant_id, conversation_id, device_id, role, content, turn_index,
                intent_category, created_at
            )
            SELECT ?, ?, device_id, role, content, turn_index, intent_category, created_at
            FROM history
            WHERE device_id = ?
            ORDER BY id
            """,
            (tenant_id, conversation_id, device_id),
        )
    conn.commit()
