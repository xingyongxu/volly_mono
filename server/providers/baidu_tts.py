"""百度 TTS 适配器 — 接口定义，实现待补"""

from providers.base import BaseTTSProvider


class BaiduTTSProvider(BaseTTSProvider):
    name = "baidu"

    def __init__(self, api_key: str, secret_key: str):
        self.api_key = api_key
        self.secret_key = secret_key

    async def synthesize(self, text: str, voice_id: str = "0",
                         speed: float = 1.0, **kwargs) -> bytes:
        # TODO: 实现百度 TTS REST API 调用
        raise NotImplementedError("BaiduTTS.synthesize() 待实现")
