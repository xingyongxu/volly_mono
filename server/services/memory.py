"""对话记忆管理 — conversations + conversation_messages"""

import os
import sqlite3
import asyncio
import uuid

from config import DB_PATH
from core.logger import get_logger

logger = get_logger("memory")


class MemoryManager:
    """基于 SQLite 的对话记忆管理器（多租户 + 会话化）"""

    _locks: dict[str, asyncio.Lock] = {}

    def __init__(self, db_path: str | None = None):
        path = db_path or DB_PATH
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)

        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA foreign_keys=ON")
        self.conn.commit()
        logger.info(f"MemoryManager initialized: {path}")

    def _get_lock(self, tenant_id: str, device_id: str) -> asyncio.Lock:
        key = f"{tenant_id}:{device_id}"
        if key not in self._locks:
            self._locks[key] = asyncio.Lock()
        return self._locks[key]

    def _next_turn_index(self, tenant_id: str, conversation_id: str) -> int:
        cursor = self.conn.execute(
            """
            SELECT MAX(turn_index) FROM conversation_messages
            WHERE tenant_id = ? AND conversation_id = ?
            """,
            (tenant_id, conversation_id),
        )
        row = cursor.fetchone()
        return (row[0] or 0) + 1

    def _get_or_create_active_conversation(
        self, tenant_id: str, device_id: str
    ) -> str:
        row = self.conn.execute(
            """
            SELECT conversation_id
            FROM conversations
            WHERE tenant_id = ? AND device_id = ? AND status = 'active'
            ORDER BY started_at DESC
            LIMIT 1
            """,
            (tenant_id, device_id),
        ).fetchone()
        if row:
            return str(row["conversation_id"])

        conversation_id = f"conv-{uuid.uuid4().hex[:16]}"
        self.conn.execute(
            """
            INSERT INTO conversations (conversation_id, tenant_id, device_id)
            VALUES (?, ?, ?)
            """,
            (conversation_id, tenant_id, device_id),
        )
        return conversation_id

    async def add_turn(
        self,
        tenant_id: str,
        device_id: str,
        user_msg: str,
        assistant_msg: str,
        intent_category: str = "",
        max_turns: int = 20,
    ):
        """写入一轮对话（user + assistant）。"""
        lock = self._get_lock(tenant_id, device_id)
        async with lock:
            conversation_id = self._get_or_create_active_conversation(tenant_id, device_id)
            turn_idx = self._next_turn_index(tenant_id, conversation_id)
            self.conn.executemany(
                """
                INSERT INTO conversation_messages (
                    tenant_id, conversation_id, device_id, role, content, turn_index, intent_category
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (tenant_id, conversation_id, device_id, "user", user_msg, turn_idx, intent_category),
                    (tenant_id, conversation_id, device_id, "assistant", assistant_msg, turn_idx, intent_category),
                ],
            )
            self.conn.commit()

    async def get_history(
        self, tenant_id: str, device_id: str, max_turns: int = 20
    ) -> list[dict]:
        """获取当前活跃会话的最近若干轮消息。"""
        conversation_id = self._get_or_create_active_conversation(tenant_id, device_id)
        cursor = self.conn.execute(
            """
            SELECT role, content
            FROM conversation_messages
            WHERE tenant_id = ? AND conversation_id = ?
            ORDER BY turn_index DESC, message_id DESC
            LIMIT ?
            """,
            (tenant_id, conversation_id, max_turns * 2),
        )
        rows = cursor.fetchall()
        return [{"role": row[0], "content": row[1]} for row in reversed(rows)]

    async def get_turn_count(self, tenant_id: str, device_id: str) -> int:
        conversation_id = self._get_or_create_active_conversation(tenant_id, device_id)
        cursor = self.conn.execute(
            """
            SELECT COUNT(DISTINCT turn_index)
            FROM conversation_messages
            WHERE tenant_id = ? AND conversation_id = ?
            """,
            (tenant_id, conversation_id),
        )
        return cursor.fetchone()[0] or 0

    async def clear_history(self, tenant_id: str, device_id: str):
        """清空指定设备的所有会话与消息。"""
        lock = self._get_lock(tenant_id, device_id)
        async with lock:
            self.conn.execute(
                "DELETE FROM conversation_messages WHERE tenant_id = ? AND device_id = ?",
                (tenant_id, device_id),
            )
            self.conn.execute(
                "DELETE FROM conversations WHERE tenant_id = ? AND device_id = ?",
                (tenant_id, device_id),
            )
            self.conn.commit()
            logger.info(f"Cleared history for tenant={tenant_id} device={device_id}")
