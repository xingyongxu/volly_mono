import os
import unittest

from models.device_config import DeviceConfig
from providers.mock import MockLLMProvider
from router.llm_router import LLMRouter


class MockLlmModeTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.device_config = DeviceConfig.model_validate(
            {
                "device_id": "teddy_001",
                "device_token": "token",
                "system_prompt": "test",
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
                    "knowledge_qa": {
                        "provider": "volcengine",
                        "model": "",
                        "temperature": 0.5,
                        "max_tokens": 300,
                    },
                },
                "tts_config": {"provider": "mock", "voice_id": "mock", "speed": 1.0},
                "asr_config": {"provider": "mock", "language": "zh"},
            }
        )

    def tearDown(self):
        os.environ.pop("FORCE_MOCK_LLM", None)

    def test_llm_router_force_mock_llm(self):
        os.environ["FORCE_MOCK_LLM"] = "true"
        router = LLMRouter()
        result = router.route("你好", 0, self.device_config)
        self.assertEqual(result["provider"], "mock")
        self.assertEqual(result["model"], "mock")

    async def test_mock_llm_provider_generates_basic_tool_calls(self):
        provider = MockLLMProvider()
        tools = [
            {
                "type": "function",
                "function": {"name": "voice.stop", "description": "结束对话"},
            },
            {
                "type": "function",
                "function": {"name": "speaker.set_volume", "description": "设置音量"},
            },
            {
                "type": "function",
                "function": {"name": "servo.play_motion", "description": "播放动作"},
            },
        ]

        farewell = await provider.chat(
            [{"role": "user", "content": "再见"}],
            tools=tools,
        )
        self.assertIsInstance(farewell, dict)
        self.assertEqual(farewell["tool_calls"][0]["function"]["name"], "voice.stop")

        volume = await provider.chat(
            [{"role": "user", "content": "把音量调到 66"}],
            tools=tools,
        )
        self.assertEqual(volume["tool_calls"][0]["function"]["name"], "speaker.set_volume")
        self.assertIn("66", volume["tool_calls"][0]["function"]["arguments"])

        motion = await provider.chat(
            [{"role": "user", "content": "挥挥手"}],
            tools=tools,
        )
        self.assertEqual(motion["tool_calls"][0]["function"]["name"], "servo.play_motion")


if __name__ == "__main__":
    unittest.main()
