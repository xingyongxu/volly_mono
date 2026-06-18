import json
import importlib.util
import sys
import tempfile
import types
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.app_auth import AppAuthService, hash_password
from services.db_migrations import run_migrations
from services.device_store import DeviceStore


PROJECT_ROOT = Path(__file__).resolve().parents[1]
MIGRATIONS_DIR = PROJECT_ROOT / "migrations"
APP_API_PATH = PROJECT_ROOT / "routes" / "app_api.py"


_routes_pkg = types.ModuleType("routes")
_routes_pkg.__path__ = [str(PROJECT_ROOT / "routes")]
sys.modules.setdefault("routes", _routes_pkg)

_device_session_stub = types.ModuleType("routes.device_session")


async def _execute_mcp_tool_call(*args, **kwargs):
    return {"ok": True}


_device_session_stub._execute_mcp_tool_call = _execute_mcp_tool_call
sys.modules["routes.device_session"] = _device_session_stub

_spec = importlib.util.spec_from_file_location("isolated_app_api", APP_API_PATH)
assert _spec is not None and _spec.loader is not None
_app_api_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_app_api_module)
for _model_name in (
    "DeviceLLMConfigUpdateRequest",
    "DeviceTTSConfigUpdateRequest",
    "DeviceASRConfigUpdateRequest",
    "DeviceMemoryConfigUpdateRequest",
    "DeviceContentFilterConfigUpdateRequest",
    "DeviceLLMRoutingUpdateRequest",
    "DeviceConfigUpdateRequest",
):
    getattr(_app_api_module, _model_name).model_rebuild(_types_namespace=_app_api_module.__dict__)
app_api_router = _app_api_module.router


class AppDeviceConfigApiTest(unittest.TestCase):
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
                        },
                        {
                            "user_id": "user_001",
                            "username": "owner",
                            "password_hash": hash_password("secret"),
                            "role": "user",
                            "display_name": "Owner",
                        },
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        (self.devices_dir / "teddy_001.json").write_text(
            json.dumps(
                {
                    "tenant_id": "tenant_default",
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
                        },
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
        run_migrations(
            db_path=str(self.db_path),
            migrations_dir=str(MIGRATIONS_DIR),
            devices_dir=str(self.devices_dir),
            app_users_path=str(self.app_users_path),
        )

        app = FastAPI()
        app.include_router(app_api_router, prefix="/v1")
        app.state.device_store = DeviceStore(db_path=str(self.db_path))
        app.state.app_auth_service = AppAuthService(db_path=str(self.db_path), session_ttl_sec=60)
        app.state.connected_device_sessions = {}
        self.client = TestClient(app)

        admin_result = app.state.app_auth_service.authenticate("admin", "secret")
        owner_result = app.state.app_auth_service.authenticate("owner", "secret")
        assert admin_result is not None
        assert owner_result is not None
        self.admin_token = admin_result[1]
        self.owner_token = owner_result[1]

    def tearDown(self):
        self.client.close()
        self.tmp_dir.cleanup()

    def test_admin_can_patch_device_config(self):
        response = self.client.patch(
            "/v1/app/devices/teddy_001",
            headers={"Authorization": f"Bearer {self.admin_token}"},
            json={
                "device_name": "Teddy Admin",
                "system_prompt": "新的系统提示词",
                "group": "beta",
                "llm_config": {
                    "model": "ep-admin",
                    "temperature": 0.95,
                },
                "llm_routing": {
                    "default": {
                        "max_tokens": 300,
                    },
                    "knowledge_qa": {
                        "provider": "volcengine",
                        "model": "ep-knowledge",
                        "temperature": 0.4,
                        "max_tokens": 320,
                    },
                },
                "tts_config": {
                    "voice_id": "voice-2",
                    "speed": 1.2,
                },
                "asr_config": {
                    "language": "en",
                },
                "memory_config": {
                    "max_turns": 10,
                },
                "content_filter": {
                    "enabled": False,
                    "block_keywords": ["危险", "爆炸"],
                },
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["device_name"], "Teddy Admin")
        self.assertEqual(payload["system_prompt"], "新的系统提示词")
        self.assertEqual(payload["group"], "beta")
        self.assertEqual(payload["llm_config"]["model"], "ep-admin")
        self.assertEqual(payload["llm_config"]["temperature"], 0.95)
        self.assertEqual(payload["llm_routing"]["default"]["max_tokens"], 300)
        self.assertEqual(payload["llm_routing"]["knowledge_qa"]["model"], "ep-knowledge")
        self.assertEqual(payload["tts_config"]["voice_id"], "voice-2")
        self.assertEqual(payload["asr_config"]["language"], "en")
        self.assertEqual(payload["memory_config"]["max_turns"], 10)
        self.assertFalse(payload["content_filter"]["enabled"])
        self.assertEqual(payload["content_filter"]["block_keywords"], ["危险", "爆炸"])
        self.assertIn("update_config", payload["accessible_actions"])

    def test_non_admin_cannot_patch_device_config(self):
        response = self.client.patch(
            "/v1/app/devices/teddy_001",
            headers={"Authorization": f"Bearer {self.owner_token}"},
            json={
                "system_prompt": "普通用户不能修改",
            },
        )
        self.assertEqual(response.status_code, 403)


if __name__ == "__main__":
    unittest.main()
