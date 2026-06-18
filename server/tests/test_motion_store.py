import json
import tempfile
import unittest
from pathlib import Path

from services.db_migrations import run_migrations
from services.motion_store import MotionStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"


class MotionStoreTest(unittest.TestCase):
    def test_motion_store_crud_and_bindings_are_tenant_aware(self):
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

            store = MotionStore(db_path=str(db_path))
            motion = store.create_motion(
                name="wave",
                description="挥手",
                keyframes=[{"delay_ms": 0, "targets": [{"servo": 1, "angle": 90}]}],
                tenant_id="tenant_default",
            )
            self.assertEqual(motion["tenant_id"], "tenant_default")
            self.assertEqual(motion["id"], motion["motion_id"])

            self.assertEqual(len(store.list_motions("tenant_default")), 1)
            self.assertEqual(len(store.list_motions("tenant_other")), 0)

            added = store.bind_motion_to_devices(motion["motion_id"], ["teddy_001"], "tenant_default")
            self.assertEqual(added, 1)
            self.assertEqual(store.get_bound_devices(motion["motion_id"], "tenant_default"), ["teddy_001"])
            self.assertEqual(len(store.get_motions_for_device("teddy_001", "tenant_default")), 1)

            updated = store.update_motion(
                motion["motion_id"],
                tenant_id="tenant_default",
                description="挥手动作",
            )
            self.assertEqual(updated["description"], "挥手动作")
            self.assertTrue(store.unbind_motion_from_device(motion["motion_id"], "teddy_001", "tenant_default"))
            self.assertTrue(store.delete_motion(motion["motion_id"], "tenant_default"))


if __name__ == "__main__":
    unittest.main()
