import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from services.db_migrations import run_migrations


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


class DbMigrationsTest(unittest.TestCase):
    def test_imports_json_seed_data_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "app.db"
            devices_dir = tmp_path / "devices"
            devices_dir.mkdir()
            app_users_path = tmp_path / "app_users.json"

            (devices_dir / "teddy_001.json").write_text(
                json.dumps(
                    {
                        "device_id": "teddy_001",
                        "device_token": "token-001",
                        "system_prompt": "hello",
                        "llm_config": {
                            "provider": "volcengine",
                            "model": "",
                            "temperature": 0.7,
                            "max_tokens": 256,
                        },
                        "llm_routing": {
                            "default": {
                                "provider": "volcengine",
                                "model": "",
                                "temperature": 0.7,
                                "max_tokens": 256,
                            }
                        },
                        "tts_config": {
                            "provider": "volcengine",
                            "voice_id": "voice-1",
                            "speed": 1.0,
                        },
                        "asr_config": {
                            "provider": "volcengine",
                            "language": "zh",
                        },
                        "memory_config": {
                            "max_turns": 20,
                            "persist_interval_sec": 300,
                        },
                        "content_filter": {
                            "enabled": True,
                            "max_response_length": 200,
                            "block_keywords": ["危险"],
                        },
                        "group": "stable",
                        "owner_user_id": "user_001",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            app_users_path.write_text(
                json.dumps(
                    {
                        "users": [
                            {
                                "user_id": "user_001",
                                "username": "demo",
                                "password_hash": "hash",
                                "role": "user",
                                "display_name": "Demo User",
                            }
                        ]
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
            run_migrations(
                db_path=str(db_path),
                migrations_dir=str(MIGRATIONS_DIR),
                devices_dir=str(devices_dir),
                app_users_path=str(app_users_path),
            )

            conn = sqlite3.connect(db_path)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM tenants").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM app_users").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM devices").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM device_llm_routes").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0], 9)
            device_row = conn.execute(
                "SELECT tenant_id, release_group, device_token FROM devices WHERE device_id = 'teddy_001'"
            ).fetchone()
            self.assertEqual(device_row[0], "tenant_default")
            self.assertEqual(device_row[1], "stable")
            self.assertEqual(device_row[2], "token-001")
            conn.close()

    def test_migrates_legacy_motions_and_history(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "legacy.db"
            devices_dir = tmp_path / "devices"
            devices_dir.mkdir()
            app_users_path = tmp_path / "app_users.json"
            app_users_path.write_text('{"users": []}', encoding="utf-8")

            (devices_dir / "teddy_001.json").write_text(
                json.dumps(
                    {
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

            conn = sqlite3.connect(db_path)
            conn.execute("PRAGMA foreign_keys=ON")
            conn.executescript(
                """
                CREATE TABLE motions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT NOT NULL DEFAULT '',
                    keyframes TEXT NOT NULL DEFAULT '[]',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE motion_device_bindings (
                    motion_id INTEGER NOT NULL,
                    device_id TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    PRIMARY KEY (motion_id, device_id)
                );
                CREATE TABLE history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    turn_index INTEGER NOT NULL,
                    intent_category TEXT DEFAULT '',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                );
                """
            )
            conn.execute(
                "INSERT INTO motions (id, name, description, keyframes, created_at, updated_at) VALUES (1, 'wave', '挥手', '[]', 1, 1)"
            )
            conn.execute(
                "INSERT INTO motion_device_bindings (motion_id, device_id, created_at) VALUES (1, 'teddy_001', 1)"
            )
            conn.execute(
                "INSERT INTO history (device_id, role, content, turn_index, intent_category, created_at) VALUES ('teddy_001', 'user', '你好', 1, 'chat', '2026-01-01 00:00:00')"
            )
            conn.execute(
                "INSERT INTO history (device_id, role, content, turn_index, intent_category, created_at) VALUES ('teddy_001', 'assistant', '你好呀', 1, 'chat', '2026-01-01 00:00:01')"
            )
            conn.commit()
            conn.close()

            run_migrations(
                db_path=str(db_path),
                migrations_dir=str(MIGRATIONS_DIR),
                devices_dir=str(devices_dir),
                app_users_path=str(app_users_path),
            )

            conn = sqlite3.connect(db_path)
            motion_row = conn.execute(
                "SELECT tenant_id, motion_id, name FROM motions WHERE motion_id = 1"
            ).fetchone()
            self.assertEqual(motion_row[0], "tenant_default")
            self.assertEqual(motion_row[2], "wave")
            binding_row = conn.execute(
                "SELECT tenant_id, device_id FROM motion_device_bindings WHERE motion_id = 1"
            ).fetchone()
            self.assertEqual(binding_row[0], "tenant_default")
            conversation_row = conn.execute(
                "SELECT conversation_id, tenant_id, device_id FROM conversations WHERE device_id = 'teddy_001'"
            ).fetchone()
            self.assertEqual(conversation_row[0], "legacy-teddy_001")
            msg_count = conn.execute(
                "SELECT COUNT(*) FROM conversation_messages WHERE conversation_id = 'legacy-teddy_001'"
            ).fetchone()[0]
            self.assertEqual(msg_count, 2)
            conn.close()


if __name__ == "__main__":
    unittest.main()
