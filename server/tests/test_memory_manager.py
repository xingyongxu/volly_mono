import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from services.db_migrations import run_migrations
from services.memory import MemoryManager


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


class MemoryManagerTest(unittest.IsolatedAsyncioTestCase):
    async def test_memory_manager_uses_conversation_tables(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "app.db"
            devices_dir = tmp_path / "devices"
            devices_dir.mkdir()
            app_users_path = tmp_path / "app_users.json"
            app_users_path.write_text('{"users": []}', encoding="utf-8")

            (devices_dir / "teddy_001.json").write_text(
                json.dumps(
                    {
                        "tenant_id": "tenant_default",
                        "device_id": "teddy_001",
                        "device_token": "token-001",
                        "system_prompt": "hello",
                        "llm_config": {"provider": "mock", "model": "", "temperature": 0.7, "max_tokens": 256},
                        "tts_config": {"provider": "mock", "voice_id": "voice", "speed": 1.0},
                        "asr_config": {"provider": "mock", "language": "zh"},
                        "group": "stable",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            run_migrations(
                db_path=str(db_path),
                migrations_dir=str(MIGRATIONS_DIR),
                devices_dir=str(devices_dir),
                app_users_path=str(app_users_path),
            )

            memory = MemoryManager(db_path=str(db_path))
            await memory.add_turn("tenant_default", "teddy_001", "你好", "你好呀", intent_category="chat")
            await memory.add_turn("tenant_default", "teddy_001", "你是谁", "我是老登", intent_category="chat")

            history = await memory.get_history("tenant_default", "teddy_001", max_turns=20)
            self.assertEqual(
                history,
                [
                    {"role": "user", "content": "你好"},
                    {"role": "assistant", "content": "你好呀"},
                    {"role": "user", "content": "你是谁"},
                    {"role": "assistant", "content": "我是老登"},
                ],
            )
            self.assertEqual(await memory.get_turn_count("tenant_default", "teddy_001"), 2)

            conn = sqlite3.connect(db_path)
            conv_count = conn.execute(
                "SELECT COUNT(*) FROM conversations WHERE tenant_id = 'tenant_default' AND device_id = 'teddy_001'"
            ).fetchone()[0]
            msg_count = conn.execute(
                "SELECT COUNT(*) FROM conversation_messages WHERE tenant_id = 'tenant_default' AND device_id = 'teddy_001'"
            ).fetchone()[0]
            self.assertEqual(conv_count, 1)
            self.assertEqual(msg_count, 4)
            conn.close()

            await memory.clear_history("tenant_default", "teddy_001")
            self.assertEqual(await memory.get_turn_count("tenant_default", "teddy_001"), 0)


if __name__ == "__main__":
    unittest.main()
