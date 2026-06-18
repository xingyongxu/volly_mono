"""讯飞 TTS 适配器 — 接口定义，实现待补"""

from providers.base import BaseTTSProvider


class XfyunTTSProvider(BaseTTSProvider):
    name = "xunfei"

    def __init__(self, app_id: str, api_key: str, api_secret: str):
        self.app_id = app_id
        self.api_key = api_key
        self.api_secret = api_secret

    async def synthesize(self, text: str, voice_id: str = "xiaoyan",
                         speed: float = 1.0, **kwargs) -> bytes:
        # TODO: 实现讯飞 TTS WebSocket 调用
        raise NotImplementedError("XfyunTTS.synthesize() 待实现")
