#!/usr/bin/env bash

set -euo pipefail

BASE_URL="https://115.190.199.42"
DEVICE_ID="teddy_001"
TOKEN="dev_token_teddy_001_replace_me"
AUDIO_FILE=""
INSECURE=0

usage() {
  cat <<'EOF'
用法:
  ./tests/test_asr_api.sh --audio /path/to/audio.wav [选项]

必填参数:
  --audio PATH           要上传的音频文件，建议先用 wav / ogg / opus 文件测试

可选参数:
  --base-url URL         服务地址，默认 https://115.190.199.42
  --device-id ID         设备 ID，默认 teddy_001
  --token TOKEN          Bearer token，默认 dev_token_teddy_001_replace_me
  --insecure             跳过 HTTPS 证书校验，适用于自签名证书
  -h, --help             显示帮助

示例:
  ./tests/test_asr_api.sh --audio ./sample.wav --insecure
  ./tests/test_asr_api.sh --audio ./sample.ogg --base-url https://115.190.199.42 --insecure
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --audio)
      AUDIO_FILE="${2:-}"
      shift 2
      ;;
    --base-url)
      BASE_URL="${2:-}"
      shift 2
      ;;
    --device-id)
      DEVICE_ID="${2:-}"
      shift 2
      ;;
    --token)
      TOKEN="${2:-}"
      shift 2
      ;;
    --insecure)
      INSECURE=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      echo "未知参数: $1" >&2
      usage
      exit 1
      ;;
  esac
done

if [[ -z "$AUDIO_FILE" ]]; then
  echo "缺少 --audio 参数" >&2
  usage
  exit 1
fi

if [[ ! -f "$AUDIO_FILE" ]]; then
  echo "音频文件不存在: $AUDIO_FILE" >&2
  exit 1
fi

CURL_ARGS=(
  -sS
  -X POST
  "${BASE_URL%/}/v1/asr"
  -H "Authorization: Bearer ${TOKEN}"
  -H "Accept: application/json"
  -F "audio=@${AUDIO_FILE}"
)

if [[ "$INSECURE" -eq 1 ]]; then
  CURL_ARGS=(-k "${CURL_ARGS[@]}")
fi

echo "==> 测试地址: ${BASE_URL%/}/v1/asr"
echo "==> 设备 ID: ${DEVICE_ID}"
echo "==> 音频文件: ${AUDIO_FILE}"
echo "==> 跳过证书校验: ${INSECURE}"
echo

RESPONSE="$(curl "${CURL_ARGS[@]}")"

echo "==> 服务端响应:"
if command -v jq >/dev/null 2>&1; then
  printf '%s\n' "$RESPONSE" | jq .
else
  printf '%s\n' "$RESPONSE"
fi
