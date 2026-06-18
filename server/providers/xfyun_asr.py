"""讯飞 ASR 适配器 — 接口定义，实现待补"""

from providers.base import BaseASRProvider


class XfyunASRProvider(BaseASRProvider):
    name = "xunfei"

    def __init__(self, app_id: str, api_key: str, api_secret: str):
        self.app_id = app_id
        self.api_key = api_key
        self.api_secret = api_secret

    async def recognize(self, audio: bytes, language: str = "zh", **kwargs) -> str:
        # TODO: 实现讯飞 ASR WebSocket 调用
        raise NotImplementedError("XfyunASR.recognize() 待实现")
