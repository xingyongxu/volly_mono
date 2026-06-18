"""LLM 流式输出断句器。

逐 token 累积，遇到断句条件时 flush 出完整句子片段，
供 TTS 逐句合成、边合成边下发设备。
"""


class SentenceBuffer:
    """基于标点和长度的简易断句器。"""

    # 强断句符号（遇到即 flush，前提满足 min_len）
    HARD_BREAKS = set("。！？!?.；;…\n")
    # 弱断句符号（累积超 max_len 时可在此处断）
    SOFT_BREAKS = set("，,、：:—）)》」】～~")

    def __init__(self, min_len: int = 4, max_len: int = 50):
        """
        Args:
            min_len: 最短句子长度（太短 TTS 合成质量差）
            max_len: 单句最大长度（超过后强制在弱断句处或固定位置切断）
        """
        self.buffer = ""
        self.min_len = min_len
        self.max_len = max_len

    def feed(self, token: str) -> list[str]:
        """喂入一个 token，返回 0~N 个可发送的句子片段。"""
        self.buffer += token
        sentences: list[str] = []

        while self.buffer:
            cut_pos = self._find_cut_position()
            if cut_pos is None:
                break
            sentence = self.buffer[:cut_pos].strip()
            self.buffer = self.buffer[cut_pos:].lstrip("\n")
            if sentence:
                sentences.append(sentence)

        return sentences

    def flush(self) -> str | None:
        """流结束时，把剩余内容全部输出。"""
        rest = self.buffer.strip()
        self.buffer = ""
        return rest if rest else None

    def _find_cut_position(self) -> int | None:
        buf = self.buffer

        # 1. 扫描强断句符（必须满足 min_len）
        for i, ch in enumerate(buf):
            if ch in self.HARD_BREAKS and (i + 1) >= self.min_len:
                return i + 1  # 包含标点本身

        # 2. 超过 max_len 时，从后往前找弱断句点
        if len(buf) >= self.max_len:
            for i in range(len(buf) - 1, self.min_len - 1, -1):
                if buf[i] in self.SOFT_BREAKS:
                    return i + 1
            # 实在没有断句符，强制在 max_len 处切
            return self.max_len

        return None
