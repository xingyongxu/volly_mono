#!/bin/bash

# 测试配置
HOST="http://localhost:8000"
DEVICE_ID="teddy_001"
TOKEN="dev_token_teddy_001_replace_me"

# 颜色定义
GREEN='\033[0;32m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color

echo -e "${CYAN}==========================================${NC}"
echo -e "${CYAN}   Volly Cloud API 测试脚本 (v1.0)       ${NC}"
echo -e "${CYAN}==========================================${NC}"
echo ""

# 1. 检查服务健康状态
echo -e "${GREEN}[1/4] 测试 Health 接口...${NC}"
curl -s -X GET "${HOST}/health" | jq . || echo "Failed to reach health endpoint. Is the server running?"
echo -e "\n"

# 2. 文本对话测试
echo -e "${GREEN}[2/4] 测试 Chat 接口 (普通对话)...${NC}"
curl -s -X POST "${HOST}/v1/chat" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d "{
    \"device_id\": \"${DEVICE_ID}\",
    \"text\": \"你好，你是谁？\"
  }" | jq .
echo -e "\n"

# 3. 流式文本对话测试
echo -e "${GREEN}[3/4] 测试 Chat Stream 接口 (流式输出)...${NC}"
echo "(注意：按 Ctrl+C 可以中断流式接收)"
curl -N -s -X POST "${HOST}/v1/chat/stream" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d "{
    \"device_id\": \"${DEVICE_ID}\",
    \"text\": \"给我讲一个关于小兔子的故事吧\"
  }"
echo -e "\n\n"

# 4. 语音合成测试
echo -e "${GREEN}[4/4] 测试 TTS 接口 (生成 output.wav)...${NC}"
curl -s -X POST "${HOST}/v1/tts" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  -d "{
    \"device_id\": \"${DEVICE_ID}\",
    \"text\": \"小朋友你好，今天想听什么故事呀？\"
  }" \
  --output output.wav

if [ -f "output.wav" ]; then
    echo "✅ 音频文件已保存为 output.wav (大小: $(ls -lh output.wav | awk '{print $5}'))"
else
    echo "❌ 音频文件生成失败"
fi
echo -e "\n"

echo -e "${CYAN}==========================================${NC}"
echo -e "${CYAN}             测试完成！                   ${NC}"
echo -e "${CYAN}==========================================${NC}"
