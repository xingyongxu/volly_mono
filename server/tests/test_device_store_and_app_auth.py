import json
import tempfile
import unittest
from pathlib import Path

from services.app_auth import AppAuthService, hash_password
from services.db_migrations import run_migrations
from services.device_store import DeviceStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


class DeviceStoreAndAppAuthTest(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "app.db"
        self.devices_dir = self.tmp_path / "devices"
        self.devices_dir.mkdir()
        self.app_users_path = self.tmp_path / "app_users.json"

        self.app_users_path.write_text(
            json.dumps(
                {
                    "users": [
                        {
                            "user_id": "admin_001",
                            "username": "admin",
                            "password_hash": hash_password("secret"),
                            "role": "admin",
                            "display_name": "Admin",
                            "wechat_openid": "wx-1",
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (self.devices_dir / "teddy_001.json").write_text(
            json.dumps(
                {
                    "device_id": "teddy_001",
                    "device_name": "Teddy",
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
                        },
                        "deep_conversation": {
                            "provider": "volcengine",
                            "model": "",
                            "temperature": 0.85,
                            "max_tokens": 512,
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
                    "group": "stable",
                    "owner_user_id": "admin_001",
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        run_migrations(
            db_path=str(self.db_path),
            migrations_dir=str(MIGRATIONS_DIR),
            devices_dir=str(self.devices_dir),
            app_users_path=str(self.app_users_path),
        )

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_device_store_reads_from_sqlite_and_updates_owner_and_token(self):
        store = DeviceStore(db_path=str(self.db_path))
        config = store.get_device("teddy_001")
        self.assertIsNotNone(config)
        self.assertEqual(config.tenant_id, "tenant_default")
        self.assertEqual(config.device_name, "Teddy")
        self.assertEqual(config.group, "stable")
        self.assertIsNotNone(config.llm_routing)
        self.assertEqual(store.get_device_by_token("token-001").device_id, "teddy_001")

        updated = store.set_owner("teddy_001", None)
        self.assertIsNotNone(updated)
        self.assertIsNone(updated.owner_user_id)

        self.assertTrue(store.update_token("teddy_001", "token-002"))
        self.assertIsNone(store.get_device_by_token("token-001"))
        self.assertEqual(store.get_device_by_token("token-002").device_id, "teddy_001")

    def test_device_store_updates_editable_device_config(self):
        store = DeviceStore(db_path=str(self.db_path))
        updated = store.update_device_config(
            "teddy_001",
            {
                "device_name": "Teddy Pro",
                "system_prompt": "你是新的老登",
                "group": "beta",
                "llm_config": {
                    "model": "ep-test-model",
                    "temperature": 0.9,
                },
                "llm_routing": {
                    "knowledge_qa": {
                        "provider": "volcengine",
                        "model": "ep-knowledge",
                        "temperature": 0.4,
                        "max_tokens": 320,
                    },
                    "default": {
                        "max_tokens": 333,
                    },
                },
                "tts_config": {
                    "voice_id": "voice-2",
                    "speed": 1.2,
                },
                "memory_config": {
                    "max_turns": 12,
                },
                "content_filter": {
                    "enabled": False,
                    "block_keywords": ["危险", "爆炸"],
                },
            },
            tenant_id="tenant_default",
        )
        self.assertIsNotNone(updated)
        self.assertEqual(updated.device_name, "Teddy Pro")
        self.assertEqual(updated.system_prompt, "你是新的老登")
        self.assertEqual(updated.group, "beta")
        self.assertEqual(updated.llm_config.model, "ep-test-model")
        self.assertEqual(updated.llm_config.temperature, 0.9)
        self.assertIsNotNone(updated.llm_routing)
        self.assertEqual(updated.llm_routing.default.max_tokens, 333)
        self.assertIsNotNone(updated.llm_routing.knowledge_qa)
        self.assertEqual(updated.llm_routing.knowledge_qa.model, "ep-knowledge")
        self.assertEqual(updated.tts_config.voice_id, "voice-2")
        self.assertEqual(updated.memory_config.max_turns, 12)
        self.assertFalse(updated.content_filter.enabled)
        self.assertEqual(updated.content_filter.block_keywords, ["危险", "爆炸"])

    def test_app_auth_service_reads_users_from_sqlite(self):
        auth = AppAuthService(db_path=str(self.db_path), session_ttl_sec=60)
        users = auth.list_users("tenant_default")
        self.assertEqual(len(users), 1)
        self.assertEqual(users[0].wechat_openid, "wx-1")

        result = auth.authenticate("admin", "secret")
        self.assertIsNotNone(result)
        user, token = result
        self.assertEqual(user.tenant_id, "tenant_default")
        self.assertEqual(auth.get_user_by_token(token).user_id, "admin_001")


if __name__ == "__main__":
    unittest.main()
