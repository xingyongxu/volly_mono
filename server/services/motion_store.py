"""舵机动作编排存储 — tenant-aware SQLite."""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

from config import DB_PATH, DEFAULT_TENANT_ID
from core.logger import get_logger

logger = get_logger("motion_store")


class MotionStore:
    """舵机动作编排的持久化存储

    - motions: 租户级动作资源
    - motion_device_bindings: 租户内动作-设备多对多绑定
    """

    def __init__(self, db_path: str | None = None):
        path = db_path or DB_PATH
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        logger.info(f"MotionStore initialized: {path}")

    # ─── CRUD motions ───────────────────────────────────────────

    def create_motion(
        self,
        name: str,
        description: str,
        keyframes: list[dict],
        tenant_id: str = DEFAULT_TENANT_ID,
        created_by_user_id: str | None = None,
    ) -> dict:
        self.conn.execute(
            """
            INSERT INTO motions (
                tenant_id, name, description, keyframes_json, created_by_user_id
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                tenant_id,
                name,
                description,
                json.dumps(keyframes, ensure_ascii=False),
                created_by_user_id,
            ),
        )
        self.conn.commit()
        return self.get_motion_by_name(name, tenant_id)  # type: ignore

    def update_motion(
        self,
        motion_id: int,
        tenant_id: str = DEFAULT_TENANT_ID,
        **fields,
    ) -> dict | None:
        allowed = {"name", "description", "keyframes"}
        updates = []
        values: list[Any] = []
        for k, v in fields.items():
            if k not in allowed:
                continue
            if k == "keyframes":
                v = json.dumps(v, ensure_ascii=False)
                k = "keyframes_json"
            updates.append(f"{k} = ?")
            values.append(v)
        if not updates:
            return self.get_motion(motion_id, tenant_id)
        updates.append("updated_at = CURRENT_TIMESTAMP")
        values.extend([tenant_id, motion_id])
        self.conn.execute(
            f"""
            UPDATE motions
            SET {', '.join(updates)}
            WHERE tenant_id = ? AND motion_id = ?
            """,
            values,
        )
        self.conn.commit()
        return self.get_motion(motion_id, tenant_id)

    def delete_motion(self, motion_id: int, tenant_id: str = DEFAULT_TENANT_ID) -> bool:
        cursor = self.conn.execute(
            "DELETE FROM motions WHERE tenant_id = ? AND motion_id = ?",
            (tenant_id, motion_id),
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def get_motion(self, motion_id: int, tenant_id: str | None = None) -> dict | None:
        if tenant_id:
            row = self.conn.execute(
                "SELECT * FROM motions WHERE tenant_id = ? AND motion_id = ?",
                (tenant_id, motion_id),
            ).fetchone()
        else:
            row = self.conn.execute(
                "SELECT * FROM motions WHERE motion_id = ?",
                (motion_id,),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def get_motion_by_name(self, name: str, tenant_id: str = DEFAULT_TENANT_ID) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM motions WHERE tenant_id = ? AND name = ?",
            (tenant_id, name),
        ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_motions(self, tenant_id: str | None = None) -> list[dict]:
        if tenant_id:
            rows = self.conn.execute(
                "SELECT * FROM motions WHERE tenant_id = ? ORDER BY created_at DESC",
                (tenant_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM motions ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    # ─── Bind / Unbind ──────────────────────────────────────────

    def bind_motion_to_devices(
        self,
        motion_id: int,
        device_ids: list[str],
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> int:
        added = 0
        for did in device_ids:
            try:
                self.conn.execute(
                    """
                    INSERT INTO motion_device_bindings (tenant_id, motion_id, device_id)
                    VALUES (?, ?, ?)
                    """,
                    (tenant_id, motion_id, did),
                )
                added += 1
            except sqlite3.IntegrityError:
                pass  # 已绑定
        self.conn.commit()
        return added

    def unbind_motion_from_device(
        self,
        motion_id: int,
        device_id: str,
        tenant_id: str = DEFAULT_TENANT_ID,
    ) -> bool:
        cursor = self.conn.execute(
            """
            DELETE FROM motion_device_bindings
            WHERE tenant_id = ? AND motion_id = ? AND device_id = ?
            """,
            (tenant_id, motion_id, device_id),
        )
        self.conn.commit()
        return cursor.rowcount > 0

    def get_bound_devices(self, motion_id: int, tenant_id: str | None = None) -> list[str]:
        if tenant_id:
            rows = self.conn.execute(
                """
                SELECT device_id FROM motion_device_bindings
                WHERE tenant_id = ? AND motion_id = ?
                """,
                (tenant_id, motion_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT device_id FROM motion_device_bindings WHERE motion_id = ?",
                (motion_id,),
            ).fetchall()
        return [r["device_id"] for r in rows]

    def get_motions_for_device(self, device_id: str, tenant_id: str | None = None) -> list[dict]:
        if tenant_id:
            rows = self.conn.execute(
                """
                SELECT m.* FROM motions m
                INNER JOIN motion_device_bindings b
                    ON m.tenant_id = b.tenant_id AND m.motion_id = b.motion_id
                WHERE b.tenant_id = ? AND b.device_id = ?
                ORDER BY m.name
                """,
                (tenant_id, device_id),
            ).fetchall()
        else:
            rows = self.conn.execute(
                """
                SELECT m.* FROM motions m
                INNER JOIN motion_device_bindings b
                    ON m.tenant_id = b.tenant_id AND m.motion_id = b.motion_id
                WHERE b.device_id = ?
                ORDER BY m.name
                """,
                (device_id,),
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    # ─── Helpers ────────────────────────────────────────────────

    @staticmethod
    def _row_to_dict(row: sqlite3.Row | None) -> dict:
        if row is None:
            raise ValueError("row cannot be None")
        d = dict(row)
        d["id"] = d.get("motion_id")
        if "keyframes_json" in d and isinstance(d["keyframes_json"], str):
            d["keyframes"] = json.loads(d["keyframes_json"])
        elif "keyframes" in d and isinstance(d["keyframes"], str):
            d["keyframes"] = json.loads(d["keyframes"])
        return d
