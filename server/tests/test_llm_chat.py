#!/usr/bin/env python3
"""快速测试火山 ARK LLM 是否通了。

用法:
    # 方式1: 从 .env 读取
    python3 tests/test_llm_chat.py

    # 方式2: 手动传参
    python3 tests/test_llm_chat.py --api-key YOUR_KEY --model ep-xxxxx
"""

import argparse
import asyncio
import os
import sys

# 加载项目 .env
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _PROJECT_ROOT)

_env_file = os.path.join(_PROJECT_ROOT, ".env")
if os.path.exists(_env_file):
    with open(_env_file) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip())


async def main():
    parser = argparse.ArgumentParser(description="测试火山 ARK LLM")
    parser.add_argument("--api-key", default=os.getenv("VOLC_LLM_API_KEY", ""))
    parser.add_argument("--model", default=os.getenv("VOLC_LLM_MODEL", "doubao-seed-2.0-mini"))
    parser.add_argument("--prompt", default="你好，讲一个50字内的笑话")
    args = parser.parse_args()

    if not args.api_key:
        print("❌  缺少 API Key，请设置 VOLC_LLM_API_KEY 或 --api-key")
        sys.exit(1)

    print(f"=== 火山 ARK LLM 测试 ===")
    print(f"  endpoint : https://ark.cn-beijing.volces.com/api/v3")
    print(f"  model    : {args.model}")
    print(f"  prompt   : {args.prompt}")
    print()

    from providers.volcengine_llm import VolcengineLLMProvider

    provider = VolcengineLLMProvider(
        api_key=args.api_key,
        model=args.model,
    )

    # ---- 测试1: 非流式 chat ----
    print("▶ 测试1: 非流式 chat")
    try:
        result = await provider.chat(
            messages=[{"role": "user", "content": args.prompt}],
        )
        print(f"  ✅ 回复: {result}")
    except Exception as e:
        print(f"  ❌ 失败: {e}")
        sys.exit(1)

    # ---- 测试2: 流式 chat_stream ----
    print()
    print("▶ 测试2: 流式 chat_stream")
    try:
        chunks = []
        async for chunk in provider.chat_stream(
            messages=[{"role": "user", "content": "1+1等于几？"}],
        ):
            chunks.append(chunk)
            print(f"  chunk: {chunk!r}")
        print(f"  ✅ 完整回复: {''.join(chunks)}")
    except Exception as e:
        print(f"  ❌ 失败: {e}")

    # ---- 测试3: call (兼容 call_with_fallback) ----
    print()
    print("▶ 测试3: call() 统一入口")
    try:
        result = await provider.call({"messages": [{"role": "user", "content": "说'测试通过'两个字"}]})
        print(f"  ✅ 回复: {result}")
    except Exception as e:
        print(f"  ❌ 失败: {e}")

    print()
    print("=== 全部测试完成 ===")


if __name__ == "__main__":
    asyncio.run(main())
