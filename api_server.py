from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Literal
from core.agent import EchoAgent
from core.tts_service import TTSService
from core.vision_service import VisionService
from core.llm_service import LLMService
from core import observer as observer_core
from core.observer import ObservationRequest, ObserverPipeline
from core.learning import LearningError, LearningStore
from core.tasks import TaskError, TaskManager
from core.tools.confirmation import ConfirmationLookupError
from config import config, refresh_workspace_paths, save_runtime_config_values
from openai import OpenAI
import uvicorn
import asyncio
import json
import base64
import re
import os
import secrets
import speech_recognition as sr
import io
import time
import threading
import concurrent.futures
from contextlib import suppress
from core.runtime import stream_agent, call_agent, agent_execution
from core.service_errors import ServiceError, service_error, close_service
from urllib.parse import urlsplit
from datetime import datetime, timezone

app = FastAPI(title="Echo API Service")


class _SerializedWebSocket:
    def __init__(self, websocket: WebSocket):
        self._websocket = websocket
        self._send_lock = asyncio.Lock()

    def __getattr__(self, name):
        return getattr(self._websocket, name)

    async def send_json(self, payload):
        async with self._send_lock:
            await self._websocket.send_json(payload)

def _get_allowed_origins():
    raw = os.getenv("ECHO_CORS_ORIGINS") or os.getenv("CORS_ALLOW_ORIGINS")
    origins = [item.strip() for item in raw.split(",") if item.strip()] if raw else [
        "http://127.0.0.1:18000",
        "http://localhost:18000",
        "null"
    ]
    development_url = os.getenv("ECHO_DEV_RENDERER_URL", "")
    if development_url:
        parsed = urlsplit(development_url)
        if (parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1")
                and not parsed.username and not parsed.password):
            origins.append(f"{parsed.scheme}://{parsed.netloc}")
    return list(dict.fromkeys(origins))

def _read_env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}

ACCESS_TOKEN = (
    os.getenv("ECHO_ACCESS_TOKEN")
    or os.getenv("ECHO_API_TOKEN")
    or os.getenv("ACCESS_TOKEN")
)
ADMIN_TOKEN = os.getenv("ECHO_ADMIN_TOKEN") or os.getenv("ADMIN_TOKEN")
ALLOWED_ORIGINS = _get_allowed_origins()
PUBLIC_HEALTH = _read_env_flag("ECHO_PUBLIC_HEALTH", False)
PUBLIC_UI = _read_env_flag("ECHO_PUBLIC_UI", True)
WS_TICKET_TTL_SECONDS = int(os.getenv("ECHO_WS_TICKET_TTL_SECONDS", 60))
WS_TICKET_STORE: dict[str, float] = {}

def _is_loopback_host(host: str | None) -> bool:
    if not host:
        return False
    return host in ("127.0.0.1", "localhost", "::1") or host.startswith("127.")

def _is_loopback(request: Request) -> bool:
    if not request.client:
        return False
    return _is_loopback_host(request.client.host or "")

def _has_valid_access_token(token: str | None) -> bool:
    if token and ACCESS_TOKEN and token == ACCESS_TOKEN:
        return True
    if token and ADMIN_TOKEN and token == ADMIN_TOKEN:
        return True
    return False

def _has_valid_admin_token(token: str | None) -> bool:
    return bool(token and ADMIN_TOKEN and token == ADMIN_TOKEN)

def _prune_ws_tickets(now_ts: float | None = None):
    current = now_ts if now_ts is not None else time.time()
    expired = [ticket for ticket, expiry in WS_TICKET_STORE.items() if expiry <= current]
    for ticket in expired:
        WS_TICKET_STORE.pop(ticket, None)

def _issue_ws_ticket() -> tuple[str, int]:
    _prune_ws_tickets()
    ticket = secrets.token_urlsafe(24)
    expiry = time.time() + max(5, WS_TICKET_TTL_SECONDS)
    WS_TICKET_STORE[ticket] = expiry
    return ticket, int(expiry)

def _consume_ws_ticket(ticket: str | None) -> bool:
    if not ticket:
        return False
    _prune_ws_tickets()
    expiry = WS_TICKET_STORE.pop(ticket, None)
    if expiry is None:
        return False
    return expiry > time.time()

def _is_origin_allowed(origin: str | None) -> bool:
    if not origin:
        return True

    raw = origin.strip()
    if not raw:
        return True
    if raw == "null" or raw.startswith("file:"):
        return True
    normalized = raw.rstrip("/")

    allowed = {item.strip().rstrip("/") for item in ALLOWED_ORIGINS if item.strip()}
    if "*" in allowed:
        return True
    return normalized in allowed

def _require_read_access(request: Request, access_token: str | None, admin_token: str | None):
    if ACCESS_TOKEN or ADMIN_TOKEN:
        if _has_valid_access_token(access_token) or _has_valid_admin_token(admin_token):
            return
        raise HTTPException(status_code=403, detail="Forbidden")
    if not _is_loopback(request):
        raise HTTPException(status_code=403, detail="Forbidden")

def _require_write_access(request: Request, admin_token: str | None):
    if ADMIN_TOKEN:
        if not _has_valid_admin_token(admin_token):
            raise HTTPException(status_code=403, detail="Forbidden")
        return
    if not _is_loopback(request):
        raise HTTPException(status_code=403, detail="Forbidden")

async def _require_websocket_access(websocket: WebSocket) -> bool:
    host = websocket.client.host if websocket.client else ""
    origin = websocket.headers.get("origin")
    query_ticket = websocket.query_params.get("ticket")
    query_access_token = websocket.query_params.get("access_token") or websocket.query_params.get("token")
    query_admin_token = websocket.query_params.get("admin_token")
    header_access_token = websocket.headers.get("x-access-token")
    header_admin_token = websocket.headers.get("x-admin-token")

    if not _is_origin_allowed(origin):
        await websocket.close(code=1008, reason="Forbidden origin")
        return False

    if ACCESS_TOKEN or ADMIN_TOKEN:
        if _consume_ws_ticket(query_ticket):
            return True
        if (
            _has_valid_access_token(query_access_token)
            or _has_valid_access_token(header_access_token)
            or _has_valid_admin_token(query_admin_token)
            or _has_valid_admin_token(header_admin_token)
        ):
            return True
        await websocket.close(code=1008, reason="Forbidden")
        return False

    if not _is_loopback_host(host):
        await websocket.close(code=1008, reason="Forbidden")
        return False

    return True

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    origin = request.headers.get("origin")
    if not _is_origin_allowed(origin):
        return JSONResponse(status_code=403, content={"detail": "Forbidden origin"})

    path = request.url.path or "/"
    access_token = request.headers.get("x-access-token")
    admin_token = request.headers.get("x-admin-token")

    if path == "/health" and not PUBLIC_HEALTH:
        try:
            _require_read_access(request, access_token, admin_token)
        except HTTPException as exc:
            return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    if (path == "/" or path.startswith("/ui")) and not PUBLIC_UI and not _is_loopback(request):
        return JSONResponse(status_code=403, content={"detail": "Remote UI disabled"})

    return await call_next(request)

# 初始化 Agent 和 TTS
agent = EchoAgent()
tts_service = TTSService()
task_manager = TaskManager()


@app.on_event("shutdown")
def shutdown_visual_control_runtime():
    task_manager.shutdown()
    shutdown = getattr(agent, "shutdown", None)
    if callable(shutdown):
        shutdown()
    manager = getattr(agent, "visual_control_manager", None)
    if manager is not None:
        manager.shutdown()

def _trace_timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def _runtime_trace_event(event: str, level: str = "info", message: str = "", trace_id: str = "runtime", **fields):
    payload = {
        "type": "trace_event",
        "trace_id": trace_id,
        "event": event,
        "level": level,
        "timestamp": _trace_timestamp(),
        "message": message,
    }
    for key, value in fields.items():
        payload[key] = agent._sanitize_trace_value(value, key=key)
    return payload


def _control_snapshot_fields(snapshot: dict | None) -> dict:
    if not isinstance(snapshot, dict):
        return {}
    lease = snapshot.get("lease") if isinstance(snapshot.get("lease"), dict) else {}
    return {
        "session_id": snapshot.get("session_id"),
        "lease_id": lease.get("lease_id"),
        "state": snapshot.get("state"),
        "target": snapshot.get("target"),
        "objective": snapshot.get("objective"),
        "cycle_count": snapshot.get("cycle_count"),
        "action_count": snapshot.get("action_count"),
        "remaining_actions": lease.get("remaining_actions"),
        "remaining_cycles": lease.get("remaining_cycles"),
        "expires_in_seconds": lease.get("expires_in_seconds"),
        "allowed_actions": lease.get("allowed_actions"),
        "allowed_keys": lease.get("allowed_keys"),
        "allowed_buttons": lease.get("allowed_buttons"),
        "pause_reason": snapshot.get("pause_reason"),
        "last_scene_summary": snapshot.get("last_scene_summary"),
        "last_outcome": snapshot.get("last_outcome"),
        "history": snapshot.get("history") or [],
        "visual_skill_count": snapshot.get("visual_skill_count") or 0,
        "visual_skill_ids": snapshot.get("visual_skill_ids") or [],
        "visual_learning_enabled": bool(
            config.GOVERNED_LEARNING_ENABLED
            and config.VISUAL_SKILL_LEARNING_ENABLED
        ),
    }

def _transcribe_audio(audio_bytes: bytes) -> str:
    provider = (config.STT_PROVIDER or "google").lower()
    language = config.STT_LANGUAGE or "zh-CN"
    if provider == "google":
        r = sr.Recognizer()
        with sr.AudioFile(io.BytesIO(audio_bytes)) as source:
            audio = r.record(source)
        return r.recognize_google(audio, language=language)
    if provider in ("openai", "whisper"):
        if not config.STT_API_KEY:
            raise ValueError("Missing STT API Key")
        client = OpenAI(api_key=config.STT_API_KEY, base_url=config.STT_BASE_URL)
        result = client.audio.transcriptions.create(
            model=config.STT_OPENAI_MODEL,
            file=("audio.wav", audio_bytes, "audio/wav")
        )
        return result.text if hasattr(result, "text") else (result.get("text") if isinstance(result, dict) else "")
    raise ValueError(f"Unsupported STT provider: {provider}")


def sanitize_text_for_tts(text: str) -> str:
    """
    清洗文本，去除不适合 TTS 朗读的符号（如 Emoji、Markdown、动作描写、情感标签）
    """
    # 0. [新增] 去除情感标签 [emotion:xxx] 和其他可能的标签
    # 匹配 [key:value] 格式，更宽泛地匹配 value 部分，防止特殊字符漏网
    text = re.sub(r'\[\w+:[^\]]+\]', '', text)
    
    # 1. 去除 Emoji (简单范围匹配)
    # 这是一个比较宽泛的 regex，匹配常见 emoji 和图形符号
    text = re.sub(r'[\U00010000-\U0010ffff]', '', text)
    
    # 2. 去除 Markdown 粗体/斜体符号 (*, **)
    text = text.replace("**", "").replace("*", "")
    
    # 3. 去除括号内的动作描写 (e.g., （笑）, (叹气))
    # 匹配中文全角括号和英文半角括号
    text = re.sub(r'（.*?）', '', text)
    text = re.sub(r'\(.*?\)', '', text)
    
    # 4. 替换换行符为逗号或句号，增加自然停顿
    text = text.replace("\n", "，")
    
    # 5. 去除多余空格
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text

vision_service = agent.vision


class RuntimeConfigUpdate(BaseModel):
    primary_api_key: str | None = None
    primary_base_url: str | None = None
    primary_model_name: str | None = None
    vision_api_key: str | None = None
    vision_base_url: str | None = None
    vision_model_name: str | None = None
    workspace_root: str | None = None


class LearningReviewRequest(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = None


class TaskCreateRequest(BaseModel):
    prompt: str
    title: str | None = None


class TaskConfirmationRequest(BaseModel):
    confirmation_id: str
    approved: bool


def _get_learning_store() -> LearningStore:
    store = getattr(agent, "learning", None)
    if store is None:
        store = LearningStore()
        agent.learning = store
    return store


def _learning_http_error(error: LearningError):
    status_code = {
        "not_found": 404,
        "review_conflict": 409,
        "store_unreadable": 503,
        "store_invalid": 503,
        "store_write_failed": 503,
    }.get(error.error_type, 400)
    raise HTTPException(
        status_code=status_code,
        detail={"error_type": error.error_type, "message": str(error)},
    ) from error


def _task_http_error(error: TaskError):
    raise HTTPException(
        status_code=error.status_code,
        detail={"error_type": error.error_type, "message": str(error)},
    ) from error


def _normalize_workspace_root(workspace_root: str) -> str:
    cleaned = (workspace_root or "").strip()
    if not cleaned:
        raise HTTPException(status_code=400, detail="workspace_root is required")
    expanded = os.path.abspath(os.path.expanduser(cleaned))
    if os.path.exists(expanded) and not os.path.isdir(expanded):
        raise HTTPException(status_code=400, detail="workspace_root must be a directory")
    try:
        os.makedirs(expanded, exist_ok=True)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"failed to create workspace_root: {e}")
    return expanded


def _apply_workspace_root(workspace_root: str | None):
    if workspace_root is None:
        return None
    normalized = _normalize_workspace_root(workspace_root)
    previous = os.path.abspath(config.WORKSPACE_ROOT)
    save_runtime_config_values({"workspace_root": normalized})
    refresh_workspace_paths(normalized)
    os.environ["ECHO_WORKSPACE_ROOT"] = normalized
    agent.refresh_runtime_resources()
    return normalized if normalized != previous else None


def _apply_runtime_config(update: RuntimeConfigUpdate):
    """应用运行时模型配置，并重建相关服务实例。"""
    changed = []

    workspace_changed = _apply_workspace_root(update.workspace_root)
    if workspace_changed:
        changed.append("WORKSPACE_ROOT")

    def set_if_present(value: str | None, attr_name: str, env_name: str):
        if value is None:
            return
        cleaned = value.strip()
        if cleaned == "":
            return
        setattr(config, attr_name, cleaned)
        os.environ[env_name] = cleaned
        changed.append(attr_name)

    set_if_present(update.primary_api_key, "PRIMARY_API_KEY", "PRIMARY_MODEL_API_KEY")
    set_if_present(update.primary_base_url, "PRIMARY_BASE_URL", "PRIMARY_MODEL_BASE_URL")
    set_if_present(update.primary_model_name, "PRIMARY_MODEL_NAME", "PRIMARY_MODEL")
    set_if_present(update.vision_api_key, "VISION_MODEL_API_KEY", "VISION_MODEL_API_KEY")
    set_if_present(update.vision_base_url, "VISION_MODEL_BASE_URL", "VISION_MODEL_BASE_URL")
    set_if_present(update.vision_model_name, "VISION_MODEL", "VISION_MODEL")

    # 兼容旧代码别名，保持 LLMService 与老调用路径一致
    config.LLM_API_KEY = config.PRIMARY_API_KEY
    config.LLM_BASE_URL = config.PRIMARY_BASE_URL
    config.LLM_MODEL = config.PRIMARY_MODEL_NAME

    if changed:
        # 仅重建受配置影响的服务，避免不必要的重启。
        close_service(agent.llm)
        close_service(agent.vision)
        agent.llm = LLMService()
        try:
            agent.vision = VisionService()
        except Exception:
            agent.vision = None
            agent._capability_errors['vision'] = 'initialization_failed'
        else:
            getattr(agent, '_capability_errors', {}).pop('vision', None)
        global vision_service
        vision_service = agent.vision

    return changed


def _decode_image_payload(image_data_str: str) -> tuple[bytes, str]:
    mime_type = "image/jpeg"
    if "base64," in image_data_str:
        header, encoded = image_data_str.split("base64,", 1)
        if "data:" in header and ";" in header:
            mime_type = header.split("data:", 1)[1].split(";", 1)[0]
        return base64.b64decode(encoded), mime_type
    return base64.b64decode(image_data_str), mime_type


def _normalize_observer_game_context(message_data: dict) -> dict:
    game_context = message_data.get("game_context") or {"name": "General"}
    if not isinstance(game_context, dict):
        return {"name": "General"}
    name = str(game_context.get("name") or "General").strip() or "General"
    return {"name": name}


def _build_observer_chat_input(result, decision) -> str:
    if result.category == "SOFTSPEAK":
        hint = "请用一句非常简短、自然、像陪在旁边一样的评论回应。"
    else:
        hint = "请根据这个视觉事件，用一句简短自然的话回应。"
    return f"【系统视觉观察】用户屏幕当前显示：{result.description}。{hint}"


async def _process_observer_payload(
    websocket: WebSocket,
    message_data: dict,
    image_bytes: bytes,
    mime_type: str,
    change_detector,
    cancel_signal=None,
    state=None,
):
    cancel_signal = cancel_signal or threading.Event()
    game_context = _normalize_observer_game_context(message_data)
    source_type = "auto_observe" if message_data.get("type") == "auto_observe" else "screen"
    source_title = game_context.get("name", "General")

    pipeline = ObserverPipeline(
        vision_service=vision_service,
        change_detector=change_detector,
    )
    result, decision = await call_agent(agent, lambda: pipeline.observe(
        ObservationRequest(
            image_bytes=image_bytes,
            mime_type=mime_type,
            mode="observer",
            game_context=game_context,
            source_type=source_type,
            source_title=source_title,
            source_id=str(message_data.get('source_id') or '')[:300],
        ),
        observer_state=state if state is not None else observer_core.ObserverState(),
        now_ts=time.monotonic(),
        apply_change_filter=False,
        use_policy=True,
    ), cancel_signal)

    if result.skipped:
        return None

    if not result.ok:
        print(f"[Observer] Error: {result.error_type} {result.message}")
        await websocket.send_json(_runtime_trace_event(
            "observer_error",
            level="error",
            message=result.message,
            source_type=result.source_type,
            source_title=result.source_title,
            error_type=result.error_type or "observer_error",
            retryable=result.retryable,
        ))
        await websocket.send_json({'type': 'warning', 'service': 'vision',
            'error_type': result.error_type, 'retryable': result.retryable, 'content': result.message})
        return None

    print(f"[Observer] Category: {result.category}, Desc: {result.description}")
    await websocket.send_json(_runtime_trace_event(
        "observer_result",
        message=result.message,
        category=result.category,
        decision=decision.action,
        source_type=result.source_type,
        source_title=result.source_title,
        content_preview=result.description,
    ))

    if decision.action == "speak":
        print(f"[Observer] Triggering Echo response ({result.category})...")
        await websocket.send_json(_runtime_trace_event(
            "observer_speak",
            message=decision.message,
            category=result.category,
            source_type=result.source_type,
            source_title=result.source_title,
        ))
        return _build_observer_chat_input(result, decision)

    if decision.action == "record":
        await call_agent(agent, lambda: agent.add_observation_to_context(result.description), cancel_signal)
        print(f"[Observer] Silent observation recorded (Category: {result.category})")
        await websocket.send_json(_runtime_trace_event(
            "observer_record",
            message=decision.message,
            category=result.category,
            source_type=result.source_type,
            source_title=result.source_title,
            content_preview=result.description,
        ))

    return None

@app.websocket("/ws/chat")
async def websocket_endpoint(websocket: WebSocket):
    if not await _require_websocket_access(websocket):
        return
    await websocket.accept()
    websocket = _SerializedWebSocket(websocket)
    print("WebSocket connected")
    connection_id = secrets.token_urlsafe(18)
    change_detector = observer_core.ObserverChangeDetector()
    observer_state = observer_core.ObserverState()
    connection_loop = asyncio.get_running_loop()
    connection_thread_id = threading.get_ident()
    connection_cancel = threading.Event()
    incoming = asyncio.Queue(maxsize=16)
    handler_task = asyncio.current_task()
    tts_task = None
    observation_epoch = 0

    async def receive_messages():
        nonlocal observation_epoch
        try:
            while True:
                data = await websocket.receive_text()
                try:
                    packet = json.loads(data)
                except (ValueError, TypeError):
                    packet = None
                if isinstance(packet, dict) and packet.get('type') == 'observer_reset':
                    observation_epoch += 1
                    observer_state.reset_context()
                    continue
                incoming.put_nowait((data, observation_epoch))
        except asyncio.QueueFull:
            await websocket.close(code=1013, reason="Too many pending requests")
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            if not connection_cancel.is_set():
                connection_cancel.set()
                handler_task.cancel()

    receiver = asyncio.create_task(receive_messages())
    
    try:
        while True:
            # 接收消息
            data, queued_observation_epoch = await incoming.get()
            message_data = json.loads(data)
            
            user_input = message_data.get("content", "")
            msg_type = message_data.get("type", "text") # text, image, audio, auto_observe
            if (msg_type == 'auto_observe' or (msg_type == 'image' and message_data.get('mode') == 'observer')) and queued_observation_epoch != observation_epoch:
                continue
            if msg_type == 'observer_reset':
                observer_state.reset_context()
                change_detector = observer_core.ObserverChangeDetector()
                continue
            enable_tts = message_data.get("enable_tts", False) # 接收前端开关状态
            allow_behavior_memory = True
            allow_l0 = False
            pending_trace_events = []

            def queue_trace_event(event):
                if threading.get_ident() == connection_thread_id:
                    pending_trace_events.append(event)
                    return
                if connection_cancel.is_set() or connection_loop.is_closed():
                    return
                send = websocket.send_json(event)
                try:
                    future = asyncio.run_coroutine_threadsafe(send, connection_loop)
                except RuntimeError:
                    send.close()
                    return
                while not connection_cancel.is_set():
                    try:
                        future.result(timeout=.05)
                        return
                    except concurrent.futures.TimeoutError:
                        continue
                    except Exception:
                        return
                future.cancel()

            async def flush_trace_events():
                while pending_trace_events:
                    await websocket.send_json(pending_trace_events.pop(0))

            control_commands = {
                "visual_control_status": "status",
                "visual_control_pause": "pause",
                "visual_control_resume": "resume",
                "visual_control_stop": "stop",
                "visual_control_emergency_stop": "emergency_stop",
            }
            if msg_type in control_commands:
                command = control_commands[msg_type]
                manager = getattr(agent, "visual_control_manager", None)
                if manager is None:
                    await websocket.send_json({
                        "type": "control_event",
                        "event": "control_command_error",
                        "level": "error",
                        "timestamp": _trace_timestamp(),
                        "message": "Continuous visual control is unavailable",
                        "command": command,
                        "error_type": "continuous_control_unavailable",
                    })
                    continue
                try:
                    if command == "status":
                        snapshot = manager.status(connection_id)
                    elif command == "pause":
                        snapshot = manager.pause(connection_id)
                    elif command == "resume":
                        snapshot = manager.resume(connection_id)
                    elif command == "stop":
                        snapshot = manager.stop(connection_id)
                    else:
                        stopped = manager.stop_owner(connection_id, "emergency_stop")
                        status_reader = getattr(manager, "status", None)
                        snapshot = (
                            status_reader(connection_id)
                            if stopped and callable(status_reader)
                            else None
                        )
                        await websocket.send_json({
                            "type": "control_event",
                            "event": "control_emergency_stop",
                            "level": "warning",
                            "timestamp": _trace_timestamp(),
                            "message": (
                                "Visual control lease revoked and stop requested"
                                if stopped
                                else "No visual control session was owned by this connection"
                            ),
                            "command": command,
                            "stopped": stopped,
                            **_control_snapshot_fields(snapshot),
                        })
                        continue
                    await websocket.send_json({
                        "type": "control_event",
                        "event": "control_command_result",
                        "level": "info",
                        "timestamp": _trace_timestamp(),
                        "message": f"Visual control command {command} completed",
                        "command": command,
                        **_control_snapshot_fields(snapshot),
                    })
                except Exception as exc:
                    await websocket.send_json({
                        "type": "control_event",
                        "event": "control_command_error",
                        "level": "error",
                        "timestamp": _trace_timestamp(),
                        "message": str(exc)[:500],
                        "command": command,
                        "error_type": getattr(exc, "error_type", "control_command_failed"),
                    })
                continue

            if msg_type in {"tool_confirmation", "control_lease_confirmation"}:
                confirmation_id = message_data.get("confirmation_id")
                approved = message_data.get("approved")
                if (
                    not isinstance(confirmation_id, str)
                    or not confirmation_id.strip()
                    or len(confirmation_id) > 256
                    or not isinstance(approved, bool)
                ):
                    await websocket.send_json({
                        "type": "tool_confirmation_error",
                        "error_type": "invalid_confirmation_message",
                        "message": "确认消息必须包含有效 confirmation_id 和布尔 approved",
                    })
                    continue
                try:
                    async for chunk in stream_agent(agent, lambda: agent.resolve_tool_confirmation(
                        confirmation_id.strip(),
                        approved,
                        connection_id,
                        event_sink=queue_trace_event,
                    ), connection_cancel):
                        await flush_trace_events()
                        await websocket.send_json({
                            "type": "chunk",
                            "content": chunk,
                            "is_final": False,
                        })
                        await asyncio.sleep(0.01)
                    await flush_trace_events()
                    await websocket.send_json({
                        "type": "done",
                        "content": "",
                        "is_final": True,
                    })
                except ConfirmationLookupError as e:
                    await websocket.send_json({
                        "type": "tool_confirmation_error",
                        "error_type": e.error_type,
                        "message": str(e),
                    })
                except Exception as e:
                    await websocket.send_json({
                        "type": "error",
                        "content": service_error('llm', e).message,
                        **service_error('llm', e).to_dict(),
                    })
                continue

            if agent.has_pending_confirmation(connection_id):
                await websocket.send_json({
                    "type": "tool_confirmation_error",
                    "error_type": "tool_confirmation_pending",
                    "message": "请先处理当前工具确认，再发送新的请求",
                })
                continue

            # 用户主动交互，重置冷却时间
            is_observer_image = msg_type == "image" and message_data.get("mode") == "observer"
            if msg_type in ["text", "audio"] or (msg_type == "image" and not is_observer_image):
                if tts_task is not None and not tts_task.done():
                    tts_task.cancel()
                    with suppress(asyncio.CancelledError):
                        await tts_task
                observer_state.reset_cooldown()

            # 处理自动观察 (Auto Observe)
            if msg_type == "auto_observe":
                try:
                    image_bytes, mime_type = _decode_image_payload(message_data.get("content", ""))
                    observe_input = await _process_observer_payload(
                        websocket,
                        message_data,
                        image_bytes,
                        mime_type,
                        change_detector,
                        connection_cancel,
                        observer_state,
                    )
                    if observe_input:
                        async for chunk in stream_agent(agent, lambda: agent.chat(
                            observe_input,
                            allow_behavior_memory=True,
                            allow_l0=True,
                            event_sink=queue_trace_event,
                            confirmation_owner=connection_id,
                        ), connection_cancel):
                            await flush_trace_events()
                            await websocket.send_json({
                                "type": "chunk",
                                "content": chunk,
                                "is_final": False
                            })
                            await asyncio.sleep(0.01)
                        await flush_trace_events()
                        await websocket.send_json({
                            "type": "done",
                            "content": "",
                            "is_final": True
                        })
                    continue

                except Exception as e:
                    error = service_error('vision', e)
                    await websocket.send_json({'type': 'error', 'content': error.message, **error.to_dict()})
                    continue

            # 处理语音消息 (STT)
            if msg_type == "audio":
                try:
                    # 1. 解码 Base64
                    audio_data_str = user_input
                    if "base64," in audio_data_str:
                        _, encoded = audio_data_str.split("base64,", 1)
                        audio_bytes = base64.b64decode(encoded)
                    else:
                        audio_bytes = base64.b64decode(audio_data_str)
                    
                    print("Recognizing speech...")
                    await websocket.send_json(_runtime_trace_event(
                        "stt_start",
                        message="Speech recognition started",
                        provider=config.STT_PROVIDER or "google",
                    ))
                    loop = asyncio.get_running_loop()
                    text = await loop.run_in_executor(None, lambda: _transcribe_audio(audio_bytes))
                    print(f"Recognized text: {text}")
                    
                    if text:
                        await websocket.send_json(_runtime_trace_event(
                            "stt_result",
                            message="Speech recognition finished",
                            content_preview=text,
                        ))
                        user_input = text
                        msg_type = "text" # 转为文本处理流程
                        
                        # 告诉前端识别结果，用于显示用户消息
                        await websocket.send_json({
                            "type": "user_input", 
                            "content": text
                        })
                    else:
                        await websocket.send_json({"type": "error", "content": "未能识别出语音"})
                        continue
                        
                except sr.UnknownValueError:
                    print("STT: UnknownValueError")
                    await websocket.send_json(_runtime_trace_event(
                        "stt_error",
                        level="error",
                        message="Speech recognition could not understand audio",
                        error_type="unknown_value",
                    ))
                    await websocket.send_json({"type": "error", "content": "听不清，请再说一遍"})
                    continue
                except sr.RequestError as e:
                    print(f"STT: RequestError {e}")
                    await websocket.send_json(_runtime_trace_event(
                        "stt_error",
                        level="error",
                        message="Speech recognition service request failed",
                        error_type="request_error",
                    ))
                    await websocket.send_json({"type": "error", "content": "语音服务连接失败，请检查网络"})
                    continue
                except ValueError as e:
                    print(f"STT: ConfigError {e}")
                    await websocket.send_json(_runtime_trace_event(
                        "stt_error",
                        level="error",
                        message="Speech recognition is not configured",
                        error_type="config_error",
                    ))
                    await websocket.send_json({"type": "error", "content": "语音服务未配置或不可用"})
                    continue
                except Exception as e:
                    print(f"STT Error: {e}")
                    await websocket.send_json(_runtime_trace_event(
                        "stt_error",
                        level="error",
                        message=f"Speech recognition failed: {str(e)}",
                        error_type="stt_exception",
                    ))
                    await websocket.send_json({"type": "error", "content": f"语音处理错误: {str(e)}"})
                    continue

            if not user_input and msg_type == "text":
                continue

            # 处理图片
            if msg_type == "image":
                try:
                    image_data_str = message_data.get("content", "")
                    mode = message_data.get("mode", "manual") # 'observer' or 'manual'
                    mime_type = "image/jpeg"
                    
                    if "base64," in image_data_str:
                        header, encoded = image_data_str.split("base64,", 1)
                        if "data:" in header and ";" in header:
                            mime_type = header.split("data:")[1].split(";")[0]
                        image_bytes = base64.b64decode(encoded)
                    else:
                        image_bytes = base64.b64decode(image_data_str)
                    
                    # [Observer Mode Logic]
                    if mode == "observer":
                        observe_input = await _process_observer_payload(
                            websocket,
                            message_data,
                            image_bytes,
                            mime_type,
                            change_detector,
                            connection_cancel,
                            observer_state,
                        )
                        if observe_input:
                            async for chunk in stream_agent(agent, lambda: agent.chat(
                                observe_input,
                                allow_behavior_memory=True,
                                allow_l0=True,
                                event_sink=queue_trace_event,
                                confirmation_owner=connection_id,
                            ), connection_cancel):
                                await flush_trace_events()
                                await websocket.send_json({
                                    "type": "chunk",
                                    "content": chunk,
                                    "is_final": False
                                })
                                await asyncio.sleep(0.01)
                            await flush_trace_events()
                            await websocket.send_json({
                                "type": "done",
                                "content": "",
                                "is_final": True
                            })
                        continue

                            
                    else:
                        # 手动模式：总是回复
                        full_response = ""
                        async for chunk in stream_agent(agent, lambda: agent.process_image(image_bytes, mime_type, allow_behavior_memory=allow_behavior_memory, allow_l0=allow_l0), connection_cancel):
                            full_response += chunk
                            await websocket.send_json({
                                "type": "chunk",
                                "content": chunk,
                                "is_final": False
                            })
                            await asyncio.sleep(0.01)
                        
                    await websocket.send_json({
                        "type": "done",
                        "content": "",
                        "is_final": True
                    })
                    
                except Exception as e:
                    error = service_error('vision', e)
                    await websocket.send_json({
                        "type": "error",
                        "content": error.message,
                        **error.to_dict(),
                    })

            # 处理文本对话
            elif msg_type == "text":
                # 流式回复 + TTS 分句缓冲
                full_response = ""
                tts_buffer = ""
                tts_queue: asyncio.Queue = asyncio.Queue(maxsize=32)
                
                # 启动 TTS 消费者任务 (Single Worker)
                tts_task = (asyncio.create_task(tts_worker(websocket, tts_queue, tts_service))
                            if enable_tts else None)
                tts_overflow = False

                async def enqueue_speech(sequence_id, text):
                    nonlocal tts_overflow
                    if tts_overflow:
                        return
                    # Reserve one slot for the terminal sentinel. Slow speech must
                    # never block text delivery, and later audio must not skip IDs.
                    if tts_queue.qsize() >= tts_queue.maxsize - 1:
                        tts_overflow = True
                        await websocket.send_json({'type': 'warning', 'service': 'tts',
                            'error_type': 'audio_queue_full', 'retryable': False,
                            'content': '语音处理较慢，已省略后续语音，文字继续。'})
                        return
                    tts_queue.put_nowait((sequence_id, text))

                # 优化分句正则：更细粒度的切分，支持逗号、分号，但保留句子结构
                # 匹配：句号、问号、感叹号、换行符、逗号、分号
                sentence_endings = re.compile(r'(?<!\.)[.!?。？！\n,，;；]+')
                
                # 最小切分长度阈值 (防止切太碎)
                MIN_SENTENCE_LENGTH = 8

                try:
                    chunk_id = 0
                    async for chunk in stream_agent(agent, lambda: agent.chat(
                        user_input,
                        allow_behavior_memory=allow_behavior_memory,
                        allow_l0=allow_l0,
                        event_sink=queue_trace_event,
                        confirmation_owner=connection_id,
                    ), connection_cancel):
                        full_response += chunk
                        tts_buffer += chunk
                        await flush_trace_events()
                        
                        # 发送文本块给前端
                        await websocket.send_json({
                            "type": "chunk",
                            "content": chunk,
                            "is_final": False
                        })

                        # TTS 生产者逻辑
                        if enable_tts:
                            # 1. 尝试寻找切分点
                            match = sentence_endings.search(tts_buffer)
                            if match:
                                # 找到结束符
                                end_pos = match.end()
                                raw_sentence = tts_buffer[:end_pos].strip()
                                
                                # 2. 智能合并策略
                                # 只有当 当前句子长度 >= 阈值，或者 缓冲区太长了，才切分
                                # 否则继续积攒，直到下一个标点或结束
                                if len(raw_sentence) >= MIN_SENTENCE_LENGTH or len(tts_buffer) > 50:
                                    tts_buffer = tts_buffer[end_pos:] # 剩余部分留给下一次
                                    
                                    # 清洗文本
                                    clean_sentence = sanitize_text_for_tts(raw_sentence)
                                    
                                    if clean_sentence:
                                        # 放入队列，生产者不等待
                                        await enqueue_speech(chunk_id, clean_sentence)
                                        chunk_id += 1

                        await asyncio.sleep(0.01)
                    
                    # 循环结束后，处理剩余的 buffer
                    if enable_tts and tts_buffer.strip():
                        raw_sentence = tts_buffer.strip()
                        clean_sentence = sanitize_text_for_tts(raw_sentence)
                        if clean_sentence:
                            await enqueue_speech(chunk_id, clean_sentence)
                            chunk_id += 1
                    
                    # 发送哨兵，通知 Worker 结束
                    if enable_tts:
                        tts_queue.put_nowait(None)
                    
                    # 发送结束标记
                    await flush_trace_events()
                    await websocket.send_json({
                        "type": "done",
                        "content": "",
                        "is_final": True
                    })
                    
                except Exception as e:
                    error = service_error('llm', e)
                    queue_trace_event(_runtime_trace_event(
                        "error",
                        level="error",
                        **error.to_dict(),
                    ))
                    await flush_trace_events()
                    await websocket.send_json({
                        "type": "error",
                        "content": error.message,
                        **error.to_dict(),
                    })
                    # 确保取消后台任务
                    if tts_task is not None and not tts_task.done():
                        tts_task.cancel()
                        with suppress(asyncio.CancelledError):
                            await tts_task
                        
    except asyncio.CancelledError:
        if not connection_cancel.is_set():
            raise
    except WebSocketDisconnect:
        print("WebSocket disconnected")
    except Exception as e:
        print(f"WebSocket error: {e}")
    finally:
        observer_state.reset_context()
        connection_cancel.set()
        receiver.cancel()
        with suppress(asyncio.CancelledError):
            await receiver
        if tts_task is not None and not tts_task.done():
            tts_task.cancel()
            with suppress(asyncio.CancelledError):
                await tts_task
        cancelled = agent.cancel_pending_confirmations(connection_id)
        if cancelled:
            print(f"WebSocket disconnected; cancelled {cancelled} pending confirmations")
        clear_discovered_tools = getattr(agent, "clear_discovered_tools", None)
        if callable(clear_discovered_tools):
            clear_discovered_tools(connection_id)
        visual_control_manager = getattr(agent, "visual_control_manager", None)
        if visual_control_manager is not None:
            visual_control_manager.stop_owner(connection_id, "owner_disconnected")

# TTS 消费者 Worker
async def tts_worker(websocket: WebSocket, queue: asyncio.Queue, service: TTSService):
    """
    单线程消费 TTS 任务队列，确保 GPU 不过载
    """
    degraded = False
    while True:
        item = await queue.get()
        if item is None:
            queue.task_done()
            break
            
        chunk_id, text = item
        if degraded:
            queue.task_done()
            continue
        try:
            await websocket.send_json(_runtime_trace_event(
                "tts_start",
                message="TTS synthesis started",
                sequence_id=chunk_id,
                content_preview=text,
            ))
            # 串行调用 TTS (耗时操作)
            audio_base64 = await service.text_to_speech(text)
            if not audio_base64:
                raise ServiceError('tts', 'invalid_response')
            
            if audio_base64:
                await websocket.send_json(_runtime_trace_event(
                    "tts_result",
                    message="TTS synthesis finished",
                    sequence_id=chunk_id,
                    audio_size=len(audio_base64),
                ))
                await websocket.send_json({
                    "type": "audio_stream", # 新类型，支持流式
                    "sequence_id": chunk_id,
                    "content": audio_base64
                })
        except Exception as e:
            degraded = True
            error = service_error('tts', e)
            try:
                await websocket.send_json(_runtime_trace_event(
                    "tts_error",
                    level="error",
                    **error.to_dict(),
                    sequence_id=chunk_id,
                ))
                await websocket.send_json({
                    "type": "warning",
                    "content": "语音生成失败，文字仍可继续；未切换语音供应商。",
                    **error.to_dict(),
                })
            except Exception:
                return
        finally:
            queue.task_done()
                    
@app.get("/health")
def health_check():
    capabilities = EchoAgent.capability_status(agent)
    error = getattr(tts_service, 'last_error', None)
    provider = tts_service.provider if tts_service.provider in ('edge', 'gpt-sovits') else 'unknown'
    capabilities['tts'] = {'status': 'degraded' if error else ('configured' if provider != 'unknown' else 'unavailable'),
        'reason': error or (None if provider != 'unknown' else 'not_configured'), 'provider': provider, 'optional': True,
        'automatic_fallback': False}
    return {"status": "ok", "model": config.PRIMARY_MODEL_NAME, "capabilities": capabilities}

@app.post("/auth/ws-ticket")
def issue_ws_ticket(
    request: Request,
    x_access_token: str | None = Header(default=None, alias="X-Access-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")
):
    _require_read_access(request, x_access_token, x_admin_token)
    ticket, expires_at = _issue_ws_ticket()
    return {
        "ok": True,
        "ticket": ticket,
        "expires_at": expires_at,
        "expires_in": max(5, WS_TICKET_TTL_SECONDS)
    }


@app.get("/runtime-config")
def get_runtime_config_status(
    request: Request,
    x_access_token: str | None = Header(default=None, alias="X-Access-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")
):
    _require_read_access(request, x_access_token, x_admin_token)
    return {
        "primary": {
            "base_url": config.PRIMARY_BASE_URL,
            "model": config.PRIMARY_MODEL_NAME,
            "api_key_set": bool(config.PRIMARY_API_KEY)
        },
        "vision": {
            "base_url": config.VISION_MODEL_BASE_URL,
            "model": config.VISION_MODEL,
            "api_key_set": bool(config.VISION_MODEL_API_KEY)
        },
        "workspace": {
            "root": config.WORKSPACE_ROOT
        }
    }


@app.post("/runtime-config")
def update_runtime_config(update: RuntimeConfigUpdate, request: Request, x_admin_token: str | None = Header(default=None, alias="X-Admin-Token")):
    _require_write_access(request, x_admin_token)
    with agent_execution(agent, threading.Event()):
        changed = _apply_runtime_config(update)
    return {
        "ok": True,
        "changed": changed,
        "active": {
            "primary_model": config.PRIMARY_MODEL_NAME,
            "vision_model": config.VISION_MODEL,
            "workspace_root": config.WORKSPACE_ROOT
        }
    }


@app.get("/learning-candidates")
def list_learning_candidates(
    request: Request,
    status: str = "pending",
    x_access_token: str | None = Header(default=None, alias="X-Access-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_read_access(request, x_access_token, x_admin_token)
    try:
        candidates = _get_learning_store().list_candidates(status)
    except LearningError as error:
        _learning_http_error(error)
    return {
        "ok": True,
        "enabled": bool(config.GOVERNED_LEARNING_ENABLED),
        "visual_learning_enabled": bool(config.VISUAL_SKILL_LEARNING_ENABLED),
        "workspace_root": config.WORKSPACE_ROOT,
        "status": status,
        "candidates": [candidate.to_dict() for candidate in candidates],
    }


@app.post("/learning-candidates/{candidate_id}/review")
def review_learning_candidate(
    candidate_id: str,
    review: LearningReviewRequest,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_write_access(request, x_admin_token)
    try:
        candidate, changed = _get_learning_store().review_candidate(
            candidate_id,
            review.decision,
            review.note or "",
        )
    except LearningError as error:
        _learning_http_error(error)
    trace_event = _runtime_trace_event(
        "learning_candidate_reviewed",
        message=f"Learning candidate review status: {candidate.status}",
        candidate_id=candidate.id,
        kind=candidate.kind,
        skill_type=candidate.skill_type,
        status=candidate.status,
        changed=changed,
    )
    return {
        "ok": True,
        "changed": changed,
        "candidate": candidate.to_dict(),
        "trace_event": trace_event,
    }


@app.get("/tasks")
def list_tasks(
    request: Request,
    x_access_token: str | None = Header(default=None, alias="X-Access-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_read_access(request, x_access_token, x_admin_token)
    try:
        tasks = task_manager.list_tasks()
    except TaskError as error:
        _task_http_error(error)
    return {
        "ok": True,
        "enabled": task_manager.enabled,
        "tasks": tasks,
    }


@app.get("/tasks/{task_id}")
def get_task(
    task_id: str,
    request: Request,
    x_access_token: str | None = Header(default=None, alias="X-Access-Token"),
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_read_access(request, x_access_token, x_admin_token)
    try:
        task = task_manager.get_task(task_id)
    except TaskError as error:
        _task_http_error(error)
    return {"ok": True, "task": task}


@app.post("/tasks", status_code=201)
def create_task(
    task: TaskCreateRequest,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_write_access(request, x_admin_token)
    try:
        created = task_manager.create_task(task.prompt, task.title)
    except TaskError as error:
        _task_http_error(error)
    return {"ok": True, "task": created}


@app.post("/tasks/{task_id}/cancel")
def cancel_task(
    task_id: str,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_write_access(request, x_admin_token)
    try:
        task = task_manager.cancel_task(task_id)
    except TaskError as error:
        _task_http_error(error)
    return {"ok": True, "task": task}


@app.post("/tasks/{task_id}/confirmation")
def resolve_task_confirmation(
    task_id: str,
    confirmation: TaskConfirmationRequest,
    request: Request,
    x_admin_token: str | None = Header(default=None, alias="X-Admin-Token"),
):
    _require_write_access(request, x_admin_token)
    try:
        task = task_manager.resolve_confirmation(
            task_id,
            confirmation.confirmation_id,
            confirmation.approved,
        )
    except TaskError as error:
        _task_http_error(error)
    return {"ok": True, "task": task}

try:
    app.mount("/ui", StaticFiles(directory=os.path.join(config.PROJECT_ROOT, "frontend"), html=True), name="static")
except Exception as e:
    print(f"Warning: Failed to mount frontend static files: {e}")

@app.get("/")
async def root():
    return RedirectResponse(url="/ui/renderer/index.html")

if __name__ == "__main__":
    reload_enabled = os.getenv("ECHO_RELOAD", "").strip().lower() in {"1", "true", "yes", "on"}
    uvicorn.run("api_server:app", host="0.0.0.0", port=18000, reload=reload_enabled)
