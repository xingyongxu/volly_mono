"""Xiaozhi-compatible minimal OTA + WebSocket endpoints."""

import asyncio
import json
import random
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, AsyncIterator

from fastapi import APIRouter, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from config import VERSION
from core.logger import get_logger
from models.device_config import DeviceConfig
from providers.mock import MockTTSProvider
from router.llm_router import LLMRouter
from services.device_store import DeviceStore
from services.filter import ContentFilter
from services.memory import MemoryManager
from services.audio_convert import (
    OpusDecodeUnavailable,
    create_opus_decoder,
    decode_opus_packet_to_pcm,
    decode_opus_packets_to_wav,
)
from services.provider_factory import get_asr_provider, get_llm_provider, get_tts_provider
from services.sentence_buffer import SentenceBuffer
from services.upstream import FallbackResponse, call_with_fallback, get_timeout_for_service
from services.vad import StreamingVAD, VADUnavailable

logger = get_logger("device_session")
router = APIRouter(tags=["device"])
llm_router = LLMRouter()


def _extract_device_id_from_http(request: Request, payload: dict | None = None) -> str:
    payload = payload or {}
    return (
        request.headers.get("Device-Id")
        or request.query_params.get("device_id")
        or payload.get("device_id")
        or ""
    )


def _extract_ws_token(websocket: WebSocket) -> str:
    auth_header = websocket.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]
    return websocket.query_params.get("token", "")


def _build_ws_url(request: Request) -> str:
    scheme = "wss" if request.url.scheme == "https" else "ws"
    host = request.headers.get("host", "localhost:8000")
    return f"{scheme}://{host}/ws"


def _server_time_payload() -> dict:
    offset = datetime.now().astimezone().utcoffset()
    timezone_offset = int(offset.total_seconds() // 60) if offset else 0
    return {
        "timestamp": int(time.time() * 1000),
        "timezone_offset": timezone_offset,
    }


def _preview_text(text: str, limit: int = 80) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + "..."


def _is_ogg_container(audio: bytes) -> bool:
    return audio.startswith(b"OggS")


def _should_enable_server_vad(listen_mode: str, audio_params: dict) -> bool:
    return listen_mode == "auto" and (audio_params.get("format") or "opus").lower() == "opus"


def _mcp_tools_to_openai_functions(mcp_tools: list[dict]) -> list[dict]:
    """将 MCP tools 转成 OpenAI function calling 格式。"""
    functions = []
    for tool in mcp_tools:
        name = tool.get("name", "")
        if not name:
            continue
        fn = {
            "type": "function",
            "function": {
                "name": name,
                "description": tool.get("description", ""),
            },
        }
        input_schema = tool.get("inputSchema")
        if isinstance(input_schema, dict):
            fn["function"]["parameters"] = input_schema
        else:
            fn["function"]["parameters"] = {"type": "object", "properties": {}}
        functions.append(fn)
    return functions


@dataclass
class _WsSessionContext:
    session_id: str
    device_id: str
    listening: bool = False
    audio_chunks: list[bytes] = field(default_factory=list)
    detected_text: str = ""
    listen_mode: str = "manual"
    hello_audio_params: dict = field(
        default_factory=lambda: {
            "format": "opus",
            "sample_rate": 16000,
            "channels": 1,
            "frame_duration": 60,
        }
    )
    stream_decoder: Any | None = None
    vad_detector: StreamingVAD | None = None
    mcp_supported: bool = False
    mcp_tools: list[dict] = field(default_factory=list)
    mcp_pending_requests: dict[str, str] = field(default_factory=dict)
    mcp_request_seq: int = 1
    speech_start_chunk_idx: int = -1

    def reset_listen_state(self) -> None:
        self.listening = False
        self.audio_chunks = []
        self.detected_text = ""
        self.stream_decoder = None
        self.vad_detector = None
        self.speech_start_chunk_idx = -1


def _normalize_mcp_payload(payload: dict) -> dict | None:
    if "payload" in payload and isinstance(payload["payload"], dict):
        rpc = dict(payload["payload"])
    elif "data" in payload:
        data = payload.get("data")
        if isinstance(data, dict):
            rpc = dict(data)
        elif isinstance(data, str):
            try:
                rpc = json.loads(data)
            except json.JSONDecodeError:
                return None
            if not isinstance(rpc, dict):
                return None
        else:
            return None
    else:
        rpc_keys = {"jsonrpc", "id", "method", "params", "result", "error"}
        present_keys = rpc_keys.intersection(payload.keys())
        if not present_keys:
            return None
        rpc = {k: payload[k] for k in present_keys}

    if "jsonrpc" not in rpc:
        rpc["jsonrpc"] = "2.0"
    return rpc


def _mcp_request_key(request_id: Any) -> str:
    return str(request_id)


def _extract_mcp_tools(result: Any) -> list[dict]:
    if not isinstance(result, dict):
        return []
    tools = result.get("tools")
    if not isinstance(tools, list):
        return []
    return [tool for tool in tools if isinstance(tool, dict)]


def _has_mcp_tool(session: _WsSessionContext | None, tool_name: str) -> bool:
    if session is None:
        return False
    return any(tool.get("name") == tool_name for tool in session.mcp_tools)


def _build_motion_prompt(motions: list[dict]) -> str:
    lines = [
        "## 可用舵机动作",
        "你可以在合适的时机调用 servo.play_motion 配合语音表达。",
        "只有在语义明显匹配时才调用，不要为了调用而调用。",
    ]
    for motion in motions:
        name = str(motion.get("name", "")).strip()
        if not name:
            continue
        description = str(motion.get("description", "")).strip() or "未填写说明"
        lines.append(f"- {name}: {description}")
    return "\n".join(lines)


async def _sync_bound_motions_for_device(
    websocket: WebSocket,
    session: _WsSessionContext,
    device_id: str,
) -> list[dict]:
    motion_store = getattr(websocket.app.state, "motion_store", None)
    if motion_store is None or not _has_mcp_tool(session, "servo.register_motion"):
        return []

    motions = motion_store.get_motions_for_device(device_id)
    if not motions:
        return []

    results = []
    for motion in motions:
        result = await _execute_mcp_tool_call(
            websocket,
            session,
            "servo.register_motion",
            {
                "name": motion["name"],
                "keyframes": motion["keyframes"],
            },
        )
        results.append({
            "name": motion["name"],
            "result": result,
        })
    logger.info(
        f"[{device_id}] auto synced bound motions count={len(results)} "
        f"names={[item['name'] for item in results]}"
    )
    return results


async def _send_mcp_jsonrpc(websocket: WebSocket, rpc: dict) -> None:
    msg = {"type": "mcp", "payload": rpc}
    await websocket.send_json(msg)
    logger.info(
        f"send >> type=mcp "
        f"method={rpc.get('method', '')} id={rpc.get('id', '')} "
        f"payload={_preview_text(json.dumps(rpc, ensure_ascii=False), 200)}"
    )


async def _send_mcp_tools_list_request(
    websocket: WebSocket,
    session: _WsSessionContext,
) -> None:
    request_id = f"mcp-tools-list-{session.mcp_request_seq}"
    session.mcp_request_seq += 1
    session.mcp_pending_requests[_mcp_request_key(request_id)] = "tools/list"
    rpc = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/list",
        "params": {},
    }
    await _send_mcp_jsonrpc(websocket, rpc)
    logger.info(
        f"\n{'='*60}\n"
        f"  [MCP] >>> 发送 tools/list 请求\n"
        f"  设备: {session.device_id}\n"
        f"  request_id: {request_id}\n"
        f"  触发时机: hello 握手完成, 设备声明 features.mcp=true\n"
        f"{'='*60}"
    )


async def _handle_mcp_message(
    websocket: WebSocket,
    session: _WsSessionContext,
    payload: dict,
) -> None:
    rpc = _normalize_mcp_payload(payload)
    if rpc is None:
        logger.warning(f"[{session.device_id}] /ws invalid mcp payload: {payload}")
        return

    request_id = rpc.get("id")
    method = rpc.get("method")

    if method:
        logger.info(
            f"[{session.device_id}] /ws mcp recv request "
            f"method={method} id={request_id}"
        )
        if method == "tools/list":
            response = {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {"tools": session.mcp_tools},
            }
            await _send_mcp_jsonrpc(websocket, response)
            logger.info(
                f"[{session.device_id}] /ws mcp send response "
                f"method=tools/list id={request_id} "
                f"tools={len(session.mcp_tools)}"
            )
        elif request_id is not None:
            error = {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {
                    "code": -32601,
                    "message": f"method not found: {method}",
                },
            }
            await _send_mcp_jsonrpc(websocket, error)
            logger.info(
                f"[{session.device_id}] /ws mcp send error "
                f"id={request_id} code=-32601"
            )
        return

    if request_id is None:
        logger.info(f"[{session.device_id}] /ws mcp notification received")
        return

    request_key = _mcp_request_key(request_id)
    pending_method = session.mcp_pending_requests.pop(request_key, "")

    # tools/call 响应 — 唤醒等待中的 Future
    if pending_method == "tools/call":
        session_key = f"_tool_call_future_{request_id}"
        future = getattr(session, session_key, None)
        if future is not None and not future.done():
            if "error" in rpc:
                future.set_result({"error": rpc["error"]})
            else:
                future.set_result(rpc.get("result", {}))
            logger.info(
                f"\n{'='*60}\n"
                f"  [MCP] <<< 收到 tools/call 响应\n"
                f"  设备: {session.device_id}\n"
                f"  request_id: {request_id}\n"
                f"{'='*60}"
            )
        else:
            logger.warning(
                f"[{session.device_id}] /ws mcp tools/call response "
                f"id={request_id} no pending future"
            )
        return

    if pending_method == "tools/list" and "result" in rpc:
        tools = _extract_mcp_tools(rpc.get("result"))
        session.mcp_tools = tools
        tool_names = [t.get("name", "?") for t in tools]
        logger.info(
            f"\n{'='*60}\n"
            f"  [MCP] <<< 收到 tools/list 响应\n"
            f"  设备: {session.device_id}\n"
            f"  request_id: {request_id}\n"
            f"  工具数量: {len(tools)}\n"
            f"  工具列表: {tool_names}\n"
            f"{'='*60}"
        )
        for i, tool in enumerate(tools):
            logger.info(
                f"  [MCP] tool[{i}] name={tool.get('name', '?')} | "
                f"desc={_preview_text(tool.get('description', ''), 100)} | "
                f"schema={_preview_text(json.dumps(tool.get('inputSchema', {}), ensure_ascii=False), 150)}"
            )
        if _has_mcp_tool(session, "servo.register_motion"):
            await _sync_bound_motions_for_device(websocket, session, session.device_id)
        return

    if "error" in rpc:
        logger.warning(
            f"[{session.device_id}] /ws mcp recv error "
            f"id={request_id} pending_method={pending_method or 'unknown'} "
            f"error={rpc.get('error')}"
        )
    else:
        logger.info(
            f"[{session.device_id}] /ws mcp recv response "
            f"id={request_id} pending_method={pending_method or 'unknown'}"
        )


async def _build_ws_reply_stream(
    device_config: DeviceConfig,
    memory: MemoryManager,
    user_text: str,
    session: _WsSessionContext | None = None,
    websocket: WebSocket | None = None,
) -> AsyncIterator[str]:
    """流式构建 LLM 回复，逐句 yield。

    策略：
    - mock provider → yield ASR 原文
    - 真实 LLM → chat_stream + SentenceBuffer 逐句 yield
    - 若 LLM 返回 tool_calls → 执行 MCP → 续接 LLM（最多 3 轮）
    """
    content_filter = ContentFilter(device_config)
    is_blocked, filtered_text = content_filter.filter_input(user_text)
    if is_blocked:
        logger.info(f"[{device_config.device_id}] /ws stream blocked by content_filter")
        yield filtered_text
        return

    history = await memory.get_history(
        device_config.tenant_id,
        device_config.device_id,
        device_config.memory_config.max_turns,
    )
    history_len = len(history) // 2
    route_result = llm_router.route(user_text, history_len, device_config)

    primary = get_llm_provider(route_result["provider"], route_result.get("model", ""))
    is_mock = getattr(primary, "name", "") == "mock"
    if is_mock:
        logger.info(
            f"[{device_config.device_id}] /ws stream fallback=asr_echo "
            f"text={_preview_text(user_text)!r}"
        )
        yield user_text
        return

    system_prompt = content_filter.build_system_prompt(device_config.system_prompt)
    if (
        websocket is not None
        and session
        and session.mcp_supported
        and _has_mcp_tool(session, "servo.play_motion")
    ):
        motion_store = getattr(websocket.app.state, "motion_store", None)
        if motion_store is not None:
            motions = motion_store.get_motions_for_device(device_config.device_id)
            if motions:
                system_prompt = f"{system_prompt}\n\n{_build_motion_prompt(motions)}"

    # 构建 messages
    messages: list[dict] = [
        {
            "role": "system",
            "content": system_prompt,
        }
    ]
    messages.extend(history)
    messages.append({"role": "user", "content": user_text})

    # 准备 MCP tools → OpenAI function calling 格式
    tools = None
    if session and session.mcp_supported and session.mcp_tools:
        tools = _mcp_tools_to_openai_functions(session.mcp_tools)

    logger.info(
        f"[{device_config.device_id}] /ws stream mode=streaming "
        f"provider={route_result['provider']} "
        f"model={route_result.get('model', '')} "
        f"intent={route_result.get('intent_category', '')} "
        f"user_text={_preview_text(user_text)!r} "
        f"messages_count={len(messages)} "
        f"tools_count={len(tools) if tools else 0}"
    )

    buffer = SentenceBuffer(min_len=4, max_len=50)
    sentence_idx = 0
    full_text = ""
    max_tool_rounds = 3

    try:
        for round_idx in range(max_tool_rounds + 1):
            tool_calls_result = None
            round_text = ""

            async for chunk in primary.chat_stream(
                messages,
                tools=tools,
                max_tokens=route_result["max_tokens"],
            ):
                # tool_calls dict（流结束时 yield）
                if isinstance(chunk, dict) and chunk.get("tool_calls"):
                    tool_calls_result = chunk["tool_calls"]
                    round_text += chunk.get("content", "")
                    continue

                # 普通文本 token
                if isinstance(chunk, str):
                    round_text += chunk
                    full_text += chunk
                    sentences = buffer.feed(chunk)
                    for sentence in sentences:
                        filtered = content_filter.filter_output(sentence)
                        if filtered:
                            sentence_idx += 1
                            logger.info(
                                f"[{device_config.device_id}] /ws stream "
                                f"sentence[{sentence_idx}] round={round_idx} "
                                f"text={_preview_text(filtered)!r}"
                            )
                            yield filtered

            if not tool_calls_result:
                # 没有 tool_calls，正常结束
                break

            # --- 处理 tool_calls ---
            # 先 flush 已积累的文本（LLM 可能先说了一句话再调工具）
            tail = buffer.flush()
            if tail:
                filtered_tail = content_filter.filter_output(tail)
                if filtered_tail:
                    sentence_idx += 1
                    logger.info(
                        f"[{device_config.device_id}] /ws stream "
                        f"sentence[{sentence_idx}](pre_tool_flush) round={round_idx} "
                        f"text={_preview_text(filtered_tail)!r}"
                    )
                    yield filtered_tail

            logger.info(
                f"[{device_config.device_id}] /ws stream tool_calls "
                f"round={round_idx} count={len(tool_calls_result)} "
                f"fns={[tc.get('function', {}).get('name', '') for tc in tool_calls_result]}"
            )

            # 将 assistant message（含 tool_calls）追加到 messages
            assistant_msg: dict = {"role": "assistant", "tool_calls": tool_calls_result}
            if round_text:
                assistant_msg["content"] = round_text
            messages.append(assistant_msg)

            # 逐个执行 MCP tool call
            has_fatal_error = False
            is_terminal_tool = False
            for tc in tool_calls_result:
                tc_id = tc.get("id", "")
                fn = tc.get("function", {})
                fn_name = fn.get("name", "")
                fn_args_str = fn.get("arguments", "{}")
                try:
                    fn_args = json.loads(fn_args_str) if isinstance(fn_args_str, str) else fn_args_str
                except json.JSONDecodeError:
                    fn_args = {}

                logger.info(
                    f"[{device_config.device_id}] /ws stream mcp tool_call "
                    f"round={round_idx} fn={fn_name} "
                    f"args={_preview_text(json.dumps(fn_args, ensure_ascii=False), 120)}"
                )

                tool_result = await _execute_mcp_tool_call(
                    websocket, session, fn_name, fn_args,
                )

                # 确定性失败（unknown tool / 超时等）不值得重试，直接中止循环
                error_msg = str(tool_result.get("error", ""))
                if error_msg:
                    logger.warning(
                        f"[{device_config.device_id}] /ws stream mcp tool_call "
                        f"round={round_idx} fn={fn_name} "
                        f"fatal_error={error_msg}, stop tool_call loop"
                    )
                    has_fatal_error = True
                    break

                # voice.stop 是终止性工具，执行完不再续接 LLM
                if fn_name.lower() in ("voice.stop",):
                    logger.info(
                        f"[{device_config.device_id}] /ws stream terminal tool "
                        f"fn={fn_name}, stop tool_call loop"
                    )
                    is_terminal_tool = True

                messages.append({
                    "role": "tool",
                    "tool_call_id": tc_id,
                    "content": json.dumps(tool_result, ensure_ascii=False),
                })

            if has_fatal_error or is_terminal_tool:
                break

            # 继续下一轮 chat_stream
            logger.info(
                f"[{device_config.device_id}] /ws stream tool_call done, "
                f"continuing round={round_idx + 1}"
            )
            continue
        else:
            # 超过 max_tool_rounds
            logger.warning(
                f"[{device_config.device_id}] /ws stream tool_call loop exceeded "
                f"max_rounds={max_tool_rounds}"
            )

    except Exception as e:
        logger.error(
            f"[{device_config.device_id}] /ws stream error: {e!r}, "
            f"collected_so_far={_preview_text(full_text)!r}"
        )
        if sentence_idx == 0:
            yield user_text
            full_text = user_text
        tail = buffer.flush()
        if tail:
            filtered_tail = content_filter.filter_output(tail)
            if filtered_tail:
                yield filtered_tail
                full_text += filtered_tail
        await memory.add_turn(
            device_config.tenant_id,
            device_config.device_id,
            user_text,
            full_text,
            intent_category=route_result.get("intent_category", ""),
            max_turns=device_config.memory_config.max_turns,
        )
        return

    # flush 剩余
    tail = buffer.flush()
    if tail:
        filtered_tail = content_filter.filter_output(tail)
        if filtered_tail:
            sentence_idx += 1
            logger.info(
                f"[{device_config.device_id}] /ws stream sentence[{sentence_idx}](tail) "
                f"text={_preview_text(filtered_tail)!r}"
            )
            yield filtered_tail

    # 如果完全没有输出，回退 echo
    if sentence_idx == 0:
        logger.warning(
            f"[{device_config.device_id}] /ws stream produced no text, fallback=echo"
        )
        yield user_text
        full_text = user_text

    reply_text = content_filter.filter_output(full_text) or full_text
    logger.info(
        f"[{device_config.device_id}] /ws stream done "
        f"sentences={sentence_idx} total_len={len(reply_text)}"
    )
    await memory.add_turn(
        device_config.tenant_id,
        device_config.device_id,
        user_text,
        reply_text,
        intent_category=route_result.get("intent_category", ""),
        max_turns=device_config.memory_config.max_turns,
    )


_STREAM_END = object()  # 生产者-消费者 sentinel，标记句子流结束

# 首句超时过渡话术
_FIRST_SENTENCE_TIMEOUT = 1.8  # 秒
_FILLER_MIN_INPUT_LEN = 5      # 用户输入少于此字数时跳过过渡话术（短指令/告别语不适合"让我想想"）
_FILLER_PHRASES = [
    "嗯嗯…",
    "好的",
]


async def _sentence_producer(
    queue: asyncio.Queue,
    device_config: DeviceConfig,
    memory: MemoryManager,
    user_text: str,
    session: _WsSessionContext | None,
    websocket: WebSocket | None,
) -> None:
    """生产者：从 LLM 流式获取句子，逐句放入队列。

    - 正常结束：放入 _STREAM_END
    - 异常：将 Exception 对象放入队列，再放 _STREAM_END
    - 消费端取到 Exception 时可自行决定如何处理
    """
    try:
        async for sentence in _build_ws_reply_stream(
            device_config, memory, user_text,
            session=session, websocket=websocket,
        ):
            await queue.put(sentence)
    except Exception as exc:
        logger.error(
            f"[{device_config.device_id}] sentence_producer error: {exc!r}"
        )
        await queue.put(exc)
    finally:
        await queue.put(_STREAM_END)


async def _execute_mcp_tool_call(
    websocket: WebSocket | None,
    session: _WsSessionContext | None,
    tool_name: str,
    arguments: dict,
    timeout_sec: float = 10.0,
) -> dict:
    """通过 WebSocket 下发 MCP tools/call 给设备，等待设备返回结果。"""
    if websocket is None or session is None or not session.mcp_supported:
        logger.warning(f"[{session.device_id if session else '?'}] mcp tools/call skipped: no ws/mcp")
        return {"error": "MCP not available"}

    request_id = f"mcp-tools-call-{session.mcp_request_seq}"
    session.mcp_request_seq += 1

    rpc = {
        "jsonrpc": "2.0",
        "id": request_id,
        "method": "tools/call",
        "params": {
            "name": tool_name,
            "arguments": arguments,
        },
    }
    session.mcp_pending_requests[_mcp_request_key(request_id)] = "tools/call"

    logger.info(
        f"\n{'='*60}\n"
        f"  [MCP] >>> 发送 tools/call 请求\n"
        f"  设备: {session.device_id}\n"
        f"  request_id: {request_id}\n"
        f"  tool: {tool_name}\n"
        f"  args: {arguments}\n"
        f"{'='*60}"
    )
    await _send_mcp_jsonrpc(websocket, rpc)

    # 等待设备返回 — 通过 session 上的 Future 机制
    future: asyncio.Future = asyncio.get_running_loop().create_future()
    session_key = f"_tool_call_future_{request_id}"
    setattr(session, session_key, future)

    try:
        result = await asyncio.wait_for(future, timeout=timeout_sec)
        logger.info(
            f"[{session.device_id}] /ws mcp tools/call result "
            f"id={request_id} tool={tool_name}"
        )
        return result
    except asyncio.TimeoutError:
        session.mcp_pending_requests.pop(_mcp_request_key(request_id), None)
        logger.warning(
            f"[{session.device_id}] /ws mcp tools/call timeout "
            f"id={request_id} tool={tool_name}"
        )
        return {"error": f"tool call timeout: {tool_name}"}
    finally:
        try:
            delattr(session, session_key)
        except AttributeError:
            pass


async def _recognize_ws_audio(
    device_config: DeviceConfig,
    audio: bytes,
    audio_packets: list[bytes] | None,
    audio_params: dict,
) -> tuple[str, bool]:
    declared_format = (audio_params.get("format") or "opus").lower()
    audio_format = declared_format
    codec = "opus" if declared_format in {"opus", "ogg"} else "raw"

    if declared_format == "opus":
        if _is_ogg_container(audio):
            audio_format = "ogg"
            codec = "opus"
            logger.info(
                f"[{device_config.device_id}] /ws audio adapted "
                f"declared_format=opus detected_container=ogg "
                f"action=use_ogg_opus bytes={len(audio)}"
            )
        else:
            # Device uploads raw Opus packets. Classic streaming ASR doesn't accept `format=opus`,
            # so we decode packets to PCM/WAV first (best-effort).
            try:
                packets = audio_packets or []
                if not packets:
                    raise OpusDecodeUnavailable("missing opus packet boundaries")
                wav_bytes = decode_opus_packets_to_wav(
                    packets,
                    sample_rate_hz=int(audio_params.get("sample_rate", 16000)),
                    channels=int(audio_params.get("channels", 1)),
                )
                audio = wav_bytes
                audio_format = "wav"
                codec = "raw"
                logger.info(
                    f"[{device_config.device_id}] /ws audio adapted "
                    f"declared_format=opus detected_container=raw_opus "
                    f"action=decode_to_wav bytes_in={len(audio_packets or [])}pkts bytes_out={len(wav_bytes)}"
                )
            except OpusDecodeUnavailable as exc:
                logger.warning(
                    f"[{device_config.device_id}] /ws audio adaptation unsupported "
                    f"declared_format=opus detected_container=raw_opus "
                    f"action=asr_fail reason={exc}"
                )
                return "", True
            except Exception as exc:
                logger.warning(
                    f"[{device_config.device_id}] /ws audio decode failed "
                    f"action=asr_fail error={exc}"
                )
                return "", True

    asr_provider = get_asr_provider(device_config.asr_config.provider)

    result = await call_with_fallback(
        asr_provider,
        asr_provider,          # 重试仍用真实 provider，不走 mock
        {
            "audio": audio,
            "language": device_config.asr_config.language,
            "device_id": device_config.device_id,
            "audio_format": audio_format,
            "codec": codec,
            "sample_rate": audio_params.get("sample_rate", 16000),
            "channels": audio_params.get("channels", 1),
            "bits": 16,
        },
        timeout_sec=get_timeout_for_service("asr"),
    )
    if isinstance(result, FallbackResponse):
        # ASR 全部失败，返回空文本 + fallback 标记
        return "", True
    return str(result), False


async def _finalize_ws_listen(
    websocket: WebSocket,
    device_id: str,
    device_config: DeviceConfig,
    memory: MemoryManager,
    audio_chunks: list[bytes],
    detected_text: str,
    hello_audio_params: dict,
    stop_reason: str,
    session: _WsSessionContext | None = None,
    speech_start_chunk_idx: int = -1,
) -> None:
    # 只送 VAD speech 区间的帧给 ASR（去除前导静音）
    if speech_start_chunk_idx >= 0 and speech_start_chunk_idx < len(audio_chunks):
        # 保留 speech 起始前 2 帧作为预留（避免截断开头）
        start = max(0, speech_start_chunk_idx - 2)
        speech_chunks = audio_chunks[start:]
        logger.info(
            f"[{device_id}] /ws asr trim: total_frames={len(audio_chunks)} "
            f"speech_start_idx={speech_start_chunk_idx} "
            f"trimmed_start={start} speech_frames={len(speech_chunks)}"
        )
    else:
        speech_chunks = audio_chunks
        logger.info(
            f"[{device_id}] /ws asr no_trim: total_frames={len(audio_chunks)} "
            f"speech_start_idx={speech_start_chunk_idx}"
        )
    audio_data = b"".join(speech_chunks)

    # 计算音频时长（用于兜底判断）
    frame_duration_ms = hello_audio_params.get("frame_duration", 60)
    audio_duration_sec = len(speech_chunks) * frame_duration_ms / 1000.0

    if detected_text:
        user_text = detected_text
        is_asr_fallback = False
    else:
        user_text, is_asr_fallback = await _recognize_ws_audio(
            device_config,
            audio_data,
            speech_chunks,
            hello_audio_params,
        )
    logger.info(
        f"[{device_id}] /ws finalize reason={stop_reason} "
        f"audio_bytes={len(audio_data)} audio_duration={audio_duration_sec:.1f}s "
        f"is_asr_fallback={is_asr_fallback} text={_preview_text(user_text)!r}"
    )
    stt_msg = {"type": "stt", "text": user_text}
    await websocket.send_json(stt_msg)
    logger.info(
        f"[{device_id}] send >> type=stt "
        f"text={_preview_text(user_text)!r}"
    )

    # --- ASR 兜底：不记入对话历史 ---
    if is_asr_fallback:
        if audio_duration_sec > 1.5:
            fallback_reply = "没听清，请再说一遍"
            logger.info(
                f"[{device_id}] /ws asr_fallback duration={audio_duration_sec:.1f}s "
                f"action=reply_unclear (not saved to history)"
            )
            await websocket.send_json({"type": "tts", "state": "start"})
            await websocket.send_json({
                "type": "tts", "state": "sentence_start", "text": fallback_reply,
            })
            # TTS 合成
            primary_tts = get_tts_provider(device_config.tts_config.provider)
            fallback_tts = MockTTSProvider()
            tts_frames = await _synthesize_sentence(
                primary_tts, fallback_tts, fallback_reply, device_config, device_id
            )
            for frame in tts_frames:
                await websocket.send_bytes(frame)
            await websocket.send_json({"type": "tts", "state": "stop"})
        else:
            logger.info(
                f"[{device_id}] /ws asr_fallback duration={audio_duration_sec:.1f}s "
                f"action=ignore_short (not saved to history)"
            )
            await websocket.send_json({"type": "tts", "state": "start"})
            await websocket.send_json({"type": "tts", "state": "stop"})
        return

    # --- 流式 TTS 下发：队列 + 生产者-消费者 ---
    primary_tts = get_tts_provider(device_config.tts_config.provider)
    fallback_tts = MockTTSProvider()

    logger.info(f"[{device_id}] send >> type=tts state=start")
    await websocket.send_json({"type": "tts", "state": "start"})

    # maxsize=2: 允许 LLM 预取最多 2 句，TTS 慢时自动背压暂停生产者
    sentence_queue: asyncio.Queue = asyncio.Queue(maxsize=2)
    producer = asyncio.create_task(
        _sentence_producer(
            sentence_queue, device_config, memory, user_text,
            session=session, websocket=websocket,
        )
    )

    sentence_idx = 0
    total_audio_frames = 0
    total_audio_bytes = 0
    producer_error: Exception | None = None
    is_first_sentence = True

    try:
        while True:
            # 首句超时：短输入（告别/指令）跳过，长输入 1.2s 未出首句则下发过渡话术
            if is_first_sentence:
                use_filler = len(user_text) >= _FILLER_MIN_INPUT_LEN
                try:
                    item = await asyncio.wait_for(
                        sentence_queue.get(),
                        timeout=_FIRST_SENTENCE_TIMEOUT if use_filler else None,
                    )
                except asyncio.TimeoutError:
                    filler = random.choice(_FILLER_PHRASES)
                    logger.info(
                        f"[{device_id}] first sentence timeout "
                        f"({_FIRST_SENTENCE_TIMEOUT}s), sending filler: {filler!r}"
                    )
                    # 下发过渡话术
                    await websocket.send_json({
                        "type": "tts",
                        "state": "sentence_start",
                        "text": filler,
                    })
                    filler_frames = await _synthesize_sentence(
                        primary_tts, fallback_tts, filler, device_config, device_id
                    )
                    if filler_frames:
                        for frame in filler_frames:
                            await websocket.send_bytes(frame)
                    # 继续等待真正的首句
                    item = await sentence_queue.get()
                is_first_sentence = False
            else:
                item = await sentence_queue.get()

            if item is _STREAM_END:
                break

            # 生产者异常通过队列传递
            if isinstance(item, Exception):
                producer_error = item
                # 排空队列直到 _STREAM_END，确保生产者正常退出
                while True:
                    drain = await sentence_queue.get()
                    if drain is _STREAM_END:
                        break
                break

            sentence = item
            sentence_idx += 1
            logger.info(
                f"[{device_id}] /ws tts sentence[{sentence_idx}] "
                f"provider={device_config.tts_config.provider} "
                f"voice_id={device_config.tts_config.voice_id} "
                f"text={_preview_text(sentence)!r}"
            )

            # 下发 sentence_start
            await websocket.send_json({
                "type": "tts",
                "state": "sentence_start",
                "text": sentence,
            })
            logger.info(
                f"[{device_id}] send >> type=tts state=sentence_start "
                f"text={_preview_text(sentence)!r}"
            )

            # TTS 合成本句（生产者同时可继续产出下一句到队列）
            tts_frames = await _synthesize_sentence(
                primary_tts, fallback_tts, sentence, device_config, device_id
            )

            # 下发音频帧
            if tts_frames:
                frame_bytes = sum(len(f) for f in tts_frames)
                total_audio_frames += len(tts_frames)
                total_audio_bytes += frame_bytes
                logger.info(
                    f"[{device_id}] send >> type=tts audio "
                    f"sentence[{sentence_idx}] frames={len(tts_frames)} bytes={frame_bytes}"
                )
                for frame in tts_frames:
                    await websocket.send_bytes(frame)
            else:
                logger.warning(
                    f"[{device_id}] send >> type=tts audio EMPTY "
                    f"sentence[{sentence_idx}]"
                )
    finally:
        # 确保生产者被清理，防止悬挂 task
        if not producer.done():
            producer.cancel()
            try:
                await producer
            except (asyncio.CancelledError, Exception):
                pass

    if producer_error:
        logger.error(
            f"[{device_id}] /ws tts aborted due to producer error: {producer_error!r}"
        )

    logger.info(
        f"[{device_id}] send >> type=tts state=stop "
        f"total_sentences={sentence_idx} "
        f"total_frames={total_audio_frames} total_bytes={total_audio_bytes}"
    )
    await websocket.send_json({"type": "tts", "state": "stop"})


async def _synthesize_sentence(
    primary_tts,
    fallback_tts,
    text: str,
    device_config: DeviceConfig,
    device_id: str,
) -> list[bytes]:
    """对单个句子进行 TTS 合成，返回 opus frames 列表。"""

    class _WsTTSAdapter:
        def __init__(self, provider):
            self.provider = provider
            self.name = provider.name

        async def call(self, request: dict) -> dict:
            if hasattr(self.provider, "synthesize_packets"):
                packets = await self.provider.synthesize_packets(**request)
                return {"frames": packets, "frame_count": len(packets), "format": "raw_opus"}
            audio = await self.provider.synthesize(**request)
            frames = [audio] if audio else []
            return {"frames": frames, "frame_count": len(frames), "format": "binary_blob"}

    tts_result = await call_with_fallback(
        _WsTTSAdapter(primary_tts),
        _WsTTSAdapter(fallback_tts),
        {
            "text": text,
            "voice_id": device_config.tts_config.voice_id,
            "speed": device_config.tts_config.speed,
            "device_id": device_id,
            "uid": device_id,
        },
        timeout_sec=get_timeout_for_service("tts"),
    )
    if isinstance(tts_result, FallbackResponse):
        return []
    return list(tts_result.get("frames", []))


async def _handle_ota(request: Request) -> JSONResponse:
    payload: dict = {}
    if request.method == "POST":
        try:
            payload = await request.json()
        except Exception:
            payload = {}

    device_id = _extract_device_id_from_http(request, payload)
    logger.info(
        f"[{device_id or '?'}] /ota recv request "
        f"method={request.method} "
        f"headers={{Device-Id={request.headers.get('Device-Id', '')}, "
        f"User-Agent={request.headers.get('User-Agent', '')}}} "
        f"payload={payload}"
    )
    if not device_id:
        logger.warning(f"[?] /ota reject: missing device id")
        return JSONResponse(status_code=400, content={"error": "missing device id"})

    device_store: DeviceStore = request.app.state.device_store
    device_config = device_store.get_device(device_id)
    if device_config is None:
        logger.warning(f"[{device_id}] /ota reject: invalid device")
        return JSONResponse(status_code=404, content={"error": "invalid device"})

    response_content = {
        "websocket": {
            "url": _build_ws_url(request),
            "token": device_config.device_token,
            "version": 1,
        },
        "server_time": _server_time_payload(),
        "firmware": {
            "version": VERSION,
            "url": "",
            "force": 0,
        },
    }
    logger.info(
        f"[{device_id}] /ota send response "
        f"ws_url={response_content['websocket']['url']} "
        f"version={VERSION}"
    )
    return JSONResponse(content=response_content)


@router.get("/ota")
async def ota_get(request: Request):
    return await _handle_ota(request)


@router.post("/ota")
async def ota_post(request: Request):
    return await _handle_ota(request)


@router.websocket("/ws")
async def ws_session(websocket: WebSocket):
    device_store: DeviceStore = websocket.app.state.device_store
    memory: MemoryManager = websocket.app.state.memory
    connected_device_sessions: dict = websocket.app.state.connected_device_sessions

    device_id = (
        websocket.headers.get("Device-Id")
        or websocket.query_params.get("device_id")
        or ""
    )
    token = _extract_ws_token(websocket)

    if not device_id:
        await websocket.close(code=4400, reason="missing device id")
        return

    device_config = device_store.get_device(device_id)
    if device_config is None:
        await websocket.close(code=4404, reason="invalid device")
        return

    if token and token != device_config.device_token:
        await websocket.close(code=4403, reason="invalid token")
        return

    await websocket.accept()
    session = _WsSessionContext(
        session_id=f"session-{uuid.uuid4().hex[:12]}",
        device_id=device_id,
    )
    connected_device_sessions[device_id] = {
        "websocket": websocket,
        "session": session,
    }

    logger.info(f"[{device_id}] websocket connected: session={session.session_id}")

    finalize_task: asyncio.Task | None = None

    try:
        while True:
            message = await websocket.receive()

            if message["type"] == "websocket.disconnect":
                break

            text_data = message.get("text")
            if text_data is not None:
                try:
                    payload = json.loads(text_data)
                except json.JSONDecodeError:
                    logger.warning(f"[{device_id}] recv invalid json: {_preview_text(text_data, 120)}")
                    continue

                msg_type = payload.get("type")
                logger.info(
                    f"[{device_id}] recv << type={msg_type} "
                    f"payload={_preview_text(json.dumps(payload, ensure_ascii=False), 200)}"
                )
                if msg_type == "hello":
                    session.hello_audio_params.update(payload.get("audio_params") or {})
                    features = payload.get("features") or {}
                    session.mcp_supported = bool(features.get("mcp"))
                    session.mcp_tools = []
                    session.mcp_pending_requests.clear()
                    hello_response = {
                        "type": "hello",
                        "transport": "websocket",
                        "session_id": session.session_id,
                        "audio_params": {
                            "sample_rate": 24000,
                            "frame_duration": 60,
                        },
                    }
                    await websocket.send_json(hello_response)
                    logger.info(
                        f"[{device_id}] send >> type=hello "
                        f"session_id={session.session_id} "
                        f"mcp_supported={session.mcp_supported} "
                        f"audio_params={session.hello_audio_params}"
                    )
                    if session.mcp_supported:
                        logger.info(
                            f"[{device_id}] mcp tools/list 触发时机: "
                            f"hello 握手完成, 设备声明 features.mcp=true, "
                            f"立即请求设备工具列表"
                        )
                        await _send_mcp_tools_list_request(websocket, session)
                elif msg_type == "listen":
                    state = payload.get("state")
                    if state == "start":
                        session.listening = True
                        session.audio_chunks = []
                        session.detected_text = ""
                        session.listen_mode = payload.get("mode", "manual")
                        session.speech_start_chunk_idx = -1
                        session.stream_decoder = None
                        session.vad_detector = None
                        logger.info(
                            f"[{device_id}] recv << listen.start "
                            f"mode={session.listen_mode}"
                        )
                        if _should_enable_server_vad(
                            session.listen_mode,
                            session.hello_audio_params,
                        ):
                            try:
                                session.stream_decoder = create_opus_decoder(
                                    sample_rate_hz=int(
                                        session.hello_audio_params.get("sample_rate", 16000)
                                    ),
                                    channels=int(
                                        session.hello_audio_params.get("channels", 1)
                                    ),
                                )
                                session.vad_detector = StreamingVAD(
                                    sample_rate_hz=int(
                                        session.hello_audio_params.get("sample_rate", 16000)
                                    ),
                                    channels=int(
                                        session.hello_audio_params.get("channels", 1)
                                    ),
                                )
                                logger.info(
                                    f"[{device_id}] /ws server_vad enabled "
                                    f"mode={session.listen_mode} "
                                    f"format={session.hello_audio_params.get('format', 'opus')} "
                                    f"sample_rate={session.hello_audio_params.get('sample_rate', 16000)} "
                                    f"channels={session.hello_audio_params.get('channels', 1)} "
                                    f"frame_duration={session.hello_audio_params.get('frame_duration', 60)} "
                                    f"vad_frame_ms={session.vad_detector.frame_ms} "
                                    f"min_speech_frames={session.vad_detector.min_speech_frames} "
                                    f"stop_silence_ms={session.vad_detector.stop_silence_frames * session.vad_detector.frame_ms} "
                                    f"energy_threshold={session.vad_detector.energy_threshold}"
                                )
                            except (OpusDecodeUnavailable, VADUnavailable, ValueError) as exc:
                                logger.warning(
                                    f"[{device_id}] /ws server_vad disabled reason={exc}"
                                )
                        else:
                            logger.info(
                                f"[{device_id}] /ws server_vad skipped "
                                f"mode={session.listen_mode} "
                                f"format={session.hello_audio_params.get('format', 'opus')}"
                            )
                    elif state == "detect":
                        session.detected_text = payload.get("text", "")
                        logger.info(
                            f"[{device_id}] recv << listen.detect "
                            f"text={_preview_text(session.detected_text)!r}"
                        )
                    elif state == "stop":
                        if not session.listening and not session.audio_chunks:
                            logger.info(f"[{device_id}] /ws ignore duplicate listen.stop")
                            continue
                        session.listening = False
                        logger.info(
                            f"[{device_id}] recv << listen.stop "
                            f"audio_chunks={len(session.audio_chunks)} "
                            f"detected_text={_preview_text(session.detected_text)!r}"
                        )
                        if finalize_task and not finalize_task.done():
                            logger.warning(f"[{device_id}] /ws previous finalize still running")
                        finalize_task = asyncio.create_task(
                            _finalize_ws_listen(
                                websocket,
                                device_id,
                                device_config,
                                memory,
                                list(session.audio_chunks),
                                session.detected_text,
                                dict(session.hello_audio_params),
                                stop_reason="device_stop",
                                session=session,
                                speech_start_chunk_idx=session.speech_start_chunk_idx,
                            )
                        )
                        session.reset_listen_state()
                elif msg_type == "abort":
                    logger.info(
                        f"[{device_id}] recv << abort "
                        f"reason={payload.get('reason', 'unknown')}"
                    )
                    session.reset_listen_state()
                elif msg_type == "mcp":
                    await _handle_mcp_message(websocket, session, payload)

            binary_data = message.get("bytes")
            if binary_data is not None and session.listening:
                session.audio_chunks.append(binary_data)
                chunk_count = len(session.audio_chunks)
                # 第1帧、每50帧打印一次累计信息
                if chunk_count == 1 or chunk_count % 50 == 0:
                    total_bytes = sum(len(c) for c in session.audio_chunks)
                    logger.info(
                        f"[{device_id}] recv << audio binary "
                        f"frame_size={len(binary_data)} "
                        f"total_frames={chunk_count} "
                        f"total_bytes={total_bytes}"
                    )
                if session.stream_decoder is not None and session.vad_detector is not None:
                    try:
                        pcm_chunk = decode_opus_packet_to_pcm(
                            session.stream_decoder,
                            binary_data,
                            sample_rate_hz=int(
                                session.hello_audio_params.get("sample_rate", 16000)
                            ),
                        )
                        vad_result = session.vad_detector.feed(pcm_chunk)
                        if vad_result.speech_start_triggered:
                            logger.info(
                                f"[{device_id}] /ws server_vad speech_started "
                                f"mode={session.listen_mode} "
                                f"last_rms={vad_result.last_rms:.1f} "
                                f"processed_frames={vad_result.processed_frames}"
                            )
                            session.speech_start_chunk_idx = len(session.audio_chunks) - 1
                        stop_threshold_ms = (
                            session.vad_detector.stop_silence_frames
                            * session.vad_detector.frame_ms
                        )
                        if (
                            vad_result.speech_started
                            and not vad_result.last_frame_voiced
                            and vad_result.silence_ms > 0
                            and vad_result.silence_ms % 200 == 0
                        ):
                            logger.info(
                                f"[{device_id}] /ws server_vad silence_progress "
                                f"mode={session.listen_mode} "
                                f"silence_ms={vad_result.silence_ms} "
                                f"threshold_ms={stop_threshold_ms} "
                                f"last_rms={vad_result.last_rms:.1f}"
                            )
                        if vad_result.should_stop:
                            logger.info(
                                f"[{device_id}] /ws server_vad endpoint detected "
                                f"mode={session.listen_mode} action=send_listen_stop "
                                f"silence_ms={vad_result.silence_ms} "
                                f"threshold_ms={stop_threshold_ms} "
                                f"last_rms={vad_result.last_rms:.1f}"
                            )
                            listen_stop_msg = {
                                "type": "listen",
                                "state": "stop",
                                "source": "server_vad",
                            }
                            await websocket.send_json(listen_stop_msg)
                            logger.info(
                                f"[{device_id}] send >> type=listen state=stop "
                                f"source=server_vad"
                            )
                            session.listening = False
                            if finalize_task and not finalize_task.done():
                                logger.warning(f"[{device_id}] /ws previous finalize still running")
                            finalize_task = asyncio.create_task(
                                _finalize_ws_listen(
                                    websocket,
                                    device_id,
                                    device_config,
                                    memory,
                                    list(session.audio_chunks),
                                    session.detected_text,
                                    dict(session.hello_audio_params),
                                    stop_reason="server_vad",
                                    session=session,
                                    speech_start_chunk_idx=session.speech_start_chunk_idx,
                                )
                            )
                            session.reset_listen_state()
                    except Exception as exc:
                        logger.warning(
                            f"[{device_id}] /ws server_vad runtime disabled error={exc}"
                        )
                        session.stream_decoder = None
                        session.vad_detector = None

    except WebSocketDisconnect:
        logger.info(f"[{device_id}] websocket disconnected: session={session.session_id}")
    except Exception as exc:
        logger.error(f"[{device_id}] websocket error: {exc}")
        await websocket.close(code=1011, reason="server error")
    finally:
        connected_session = connected_device_sessions.get(device_id)
        if connected_session and connected_session.get("session") is session:
            connected_device_sessions.pop(device_id, None)
        if finalize_task and not finalize_task.done():
            finalize_task.cancel()
            try:
                await finalize_task
            except (asyncio.CancelledError, Exception):
                pass
