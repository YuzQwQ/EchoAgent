import json
import os
from dotenv import load_dotenv

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))

# Project-local defaults; explicit launcher/deployment values stay authoritative.
load_dotenv(dotenv_path=os.path.join(PROJECT_ROOT, ".env"), override=False)

RUNTIME_CONFIG_FILE = os.path.abspath(
    os.getenv("ECHO_RUNTIME_CONFIG_FILE", os.path.join(PROJECT_ROOT, ".echo_runtime_config.json"))
)


def load_runtime_config_file(path: str | None = None) -> dict:
    file_path = os.path.abspath(path or RUNTIME_CONFIG_FILE)
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"Warning: Failed to load runtime config: {e}")
        return {}


def save_runtime_config_values(values: dict, path: str | None = None) -> dict:
    file_path = os.path.abspath(path or config.RUNTIME_CONFIG_FILE)
    data = load_runtime_config_file(file_path)
    data.update(values)
    os.makedirs(os.path.dirname(file_path), exist_ok=True)
    tmp_path = f"{file_path}.tmp"
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, file_path)
    return data


_PERSISTED_RUNTIME_CONFIG = load_runtime_config_file()


def _resolve_workspace_root() -> str:
    return (
        os.getenv("ECHO_WORKSPACE_ROOT")
        or _PERSISTED_RUNTIME_CONFIG.get("workspace_root")
        or os.getenv("ECHO_DEFAULT_WORKSPACE_ROOT")
        or os.path.join(PROJECT_ROOT, "_echo_workspace")
    )


def refresh_workspace_paths(workspace_root: str):
    root = os.path.abspath(os.path.expanduser(workspace_root))
    config.WORKSPACE_ROOT = root
    if os.getenv("HISTORY_DIR"):
        config.HISTORY_DIR = os.path.abspath(os.getenv("HISTORY_DIR", ""))
    else:
        config.HISTORY_DIR = os.path.abspath(os.path.join(root, "history"))
    config.HISTORY_FILE = (
        os.path.join(config.HISTORY_DIR, f"conversation_{config.HISTORY_SESSION_ID}.json")
        if config.HISTORY_SESSION_ID
        else os.path.join(root, "conversation.json")
    )
    config.LEARNING_DIR = os.path.abspath(os.path.join(root, ".echo", "learning"))
    config.LEARNING_STORE_FILE = os.path.join(config.LEARNING_DIR, "candidates.json")
    return root


def _env_flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return min(maximum, max(minimum, value))

def load_system_prompt():
    """从文件加载 System Prompt"""
    try:
        candidate_paths = [
            os.path.join(PROJECT_ROOT, "core", "system_prompt.md"),
            os.path.join(os.getcwd(), "core", "system_prompt.md")
        ]
        for prompt_path in candidate_paths:
            if os.path.exists(prompt_path):
                with open(prompt_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    return content
    except Exception as e:
        print(f"Warning: Failed to load system_prompt.md: {e}")
    
    # 回退机制
    return os.getenv("SYSTEM_PROMPT", "You are Echo, a helpful AI assistant.")

class Config:
    PROJECT_ROOT = os.path.abspath(os.getenv("ECHO_PROJECT_ROOT", PROJECT_ROOT))
    RUNTIME_CONFIG_FILE = RUNTIME_CONFIG_FILE

    # --- Primary Model (Chat) ---
    # 优先读取 PRIMARY_ 前缀，回退到旧的 LLM_ 前缀以保持兼容（如果有旧配置残留）
    PRIMARY_API_KEY = os.getenv("PRIMARY_MODEL_API_KEY") or os.getenv("LLM_API_KEY", "")
    PRIMARY_BASE_URL = os.getenv("PRIMARY_MODEL_BASE_URL") or os.getenv("LLM_BASE_URL", "https://api.openai.com/v1")
    PRIMARY_MODEL_NAME = os.getenv("PRIMARY_MODEL") or os.getenv("LLM_MODEL", "gpt-3.5-turbo")

    # 兼容旧代码的别名
    LLM_API_KEY = PRIMARY_API_KEY
    LLM_BASE_URL = PRIMARY_BASE_URL
    LLM_MODEL = PRIMARY_MODEL_NAME

    # Vision Model Config
    VISION_MODEL_API_KEY = os.getenv("VISION_MODEL_API_KEY", os.getenv("DASHSCOPE_API_KEY"))
    VISION_MODEL_BASE_URL = os.getenv("VISION_MODEL_BASE_URL", "https://api.siliconflow.cn/v1")
    VISION_MODEL = os.getenv("VISION_MODEL", "qwen-vl-max")

    # Embedding Model Config
    EMBEDDING_API_KEY = os.getenv("EMBEDDING_API_KEY") or PRIMARY_API_KEY
    EMBEDDING_BASE_URL = os.getenv("EMBEDDING_BASE_URL") or PRIMARY_BASE_URL
    EMBEDDING_MODEL_ID = os.getenv("EMBEDDING_MODEL_ID", "text-embedding-3-small")

    # TTS Config
    TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge") # edge, gpt-sovits
    
    # Edge TTS Config
    EDGE_TTS_VOICE = os.getenv("EDGE_TTS_VOICE", "zh-CN-XiaoyiNeural")

    # GPT-SoVITS Config
    GPT_SOVITS_URL = os.getenv("GPT_SOVITS_URL", "http://127.0.0.1:9880/tts")

    WORKSPACE_ROOT = os.path.abspath(os.path.expanduser(_resolve_workspace_root()))
    # Agent Config记忆设置
    HISTORY_DIR = os.path.abspath(
        os.getenv("HISTORY_DIR", os.path.join(WORKSPACE_ROOT, "history"))
    )
    HISTORY_SESSION_ID = os.getenv("HISTORY_SESSION_ID", os.getenv("ECHO_SESSION_ID", ""))
    HISTORY_MAX_FILES = int(os.getenv("HISTORY_MAX_FILES", 20))
    HISTORY_MAX_FILE_MB = int(os.getenv("HISTORY_MAX_FILE_MB", 8))
    HISTORY_FILE = (
        os.path.join(HISTORY_DIR, f"conversation_{HISTORY_SESSION_ID}.json")
        if HISTORY_SESSION_ID
        else os.path.join(WORKSPACE_ROOT, "conversation.json")
    )
    LEGACY_HISTORY_FILE = os.path.join(PROJECT_ROOT, "conversation.json")
    MAX_HISTORY_ROUNDS = _env_int("MAX_HISTORY_ROUNDS", 10, 1, 100)
    HISTORY_ARCHIVE_MAX_MESSAGES = _env_int(
        "ECHO_HISTORY_ARCHIVE_MAX_MESSAGES", 500, 0, 5000
    )
    HISTORY_SEARCH_MAX_RESULTS = _env_int(
        "ECHO_HISTORY_SEARCH_MAX_RESULTS", 8, 1, 20
    )
    HISTORY_SEARCH_MAX_QUERY_CHARS = _env_int(
        "ECHO_HISTORY_SEARCH_MAX_QUERY_CHARS", 240, 1, 1000
    )
    HISTORY_SEARCH_MAX_SNIPPET_CHARS = _env_int(
        "ECHO_HISTORY_SEARCH_MAX_SNIPPET_CHARS", 500, 80, 2000
    )

    # Governed learning candidates and approved context.
    GOVERNED_LEARNING_ENABLED = _env_flag("ECHO_GOVERNED_LEARNING_ENABLED", True)
    LEARNING_DIR = os.path.abspath(os.path.join(WORKSPACE_ROOT, ".echo", "learning"))
    LEARNING_STORE_FILE = os.path.join(LEARNING_DIR, "candidates.json")
    LEARNING_MAX_CANDIDATES = int(os.getenv("ECHO_LEARNING_MAX_CANDIDATES", 500))
    LEARNING_MAX_TITLE_CHARS = int(os.getenv("ECHO_LEARNING_MAX_TITLE_CHARS", 120))
    LEARNING_MAX_CONTENT_CHARS = int(os.getenv("ECHO_LEARNING_MAX_CONTENT_CHARS", 4000))
    LEARNING_MAX_REASON_CHARS = int(os.getenv("ECHO_LEARNING_MAX_REASON_CHARS", 600))
    LEARNING_MAX_REVIEW_NOTE_CHARS = int(os.getenv("ECHO_LEARNING_MAX_REVIEW_NOTE_CHARS", 600))
    LEARNING_MAX_MEMORY_CONTEXT_ITEMS = int(
        os.getenv("ECHO_LEARNING_MAX_MEMORY_CONTEXT_ITEMS", 20)
    )
    LEARNING_MAX_SKILL_CONTEXT_ITEMS = int(
        os.getenv("ECHO_LEARNING_MAX_SKILL_CONTEXT_ITEMS", 5)
    )
    LEARNING_MAX_CONTEXT_CHARS = int(os.getenv("ECHO_LEARNING_MAX_CONTEXT_CHARS", 12000))
    LEARNING_SEARCH_MAX_RESULTS = _env_int(
        "ECHO_LEARNING_SEARCH_MAX_RESULTS", 5, 1, 20
    )
    LEARNING_SEARCH_MAX_QUERY_CHARS = _env_int(
        "ECHO_LEARNING_SEARCH_MAX_QUERY_CHARS", 240, 1, 1000
    )
    LEARNING_SEARCH_MAX_SNIPPET_CHARS = _env_int(
        "ECHO_LEARNING_SEARCH_MAX_SNIPPET_CHARS", 800, 80, 2000
    )
    VISUAL_SKILL_LEARNING_ENABLED = _env_flag(
        "ECHO_VISUAL_SKILL_LEARNING_ENABLED", False
    )
    VISUAL_FEEDBACK_MAX_RECORDS = _env_int(
        "ECHO_VISUAL_FEEDBACK_MAX_RECORDS", 500, 10, 5000
    )
    VISUAL_FEEDBACK_MAX_LABEL_CHARS = _env_int(
        "ECHO_VISUAL_FEEDBACK_MAX_LABEL_CHARS", 80, 10, 200
    )
    VISUAL_FEEDBACK_MAX_CORRECTION_CHARS = _env_int(
        "ECHO_VISUAL_FEEDBACK_MAX_CORRECTION_CHARS", 600, 80, 2000
    )
    VISUAL_SKILL_MAX_RULES = _env_int(
        "ECHO_VISUAL_SKILL_MAX_RULES", 8, 1, 20
    )
    VISUAL_SKILL_MAX_RULE_CHARS = _env_int(
        "ECHO_VISUAL_SKILL_MAX_RULE_CHARS", 300, 40, 1000
    )
    VISUAL_SKILL_MAX_TASK_CUES = _env_int(
        "ECHO_VISUAL_SKILL_MAX_TASK_CUES", 8, 1, 20
    )
    VISUAL_SKILL_MAX_TASK_CUE_CHARS = _env_int(
        "ECHO_VISUAL_SKILL_MAX_TASK_CUE_CHARS", 80, 10, 240
    )
    VISUAL_SKILL_MAX_EVIDENCE = _env_int(
        "ECHO_VISUAL_SKILL_MAX_EVIDENCE", 20, 1, 100
    )
    VISUAL_SKILL_MAX_RESULTS = _env_int(
        "ECHO_VISUAL_SKILL_MAX_RESULTS", 3, 1, 8
    )
    VISUAL_SKILL_MAX_CONTEXT_CHARS = _env_int(
        "ECHO_VISUAL_SKILL_MAX_CONTEXT_CHARS", 2400, 200, 12000
    )
    APPROVED_SKILL_MODE = os.getenv("ECHO_APPROVED_SKILL_MODE", "search").strip().lower()
    if APPROVED_SKILL_MODE not in {"search", "eager"}:
        APPROVED_SKILL_MODE = "search"

    LLM_TIMEOUT_SECONDS = float(os.getenv("LLM_TIMEOUT_SECONDS", 30))

    # Phase-one context assembly rollout. "legacy" remains the rollback path.
    CONTEXT_ASSEMBLY_MODE = os.getenv("ECHO_CONTEXT_ASSEMBLY_MODE", "new").strip().lower()
    if CONTEXT_ASSEMBLY_MODE not in {"legacy", "new"}:
        CONTEXT_ASSEMBLY_MODE = "legacy"
    CONTEXT_BUDGET_CHARS = int(os.getenv("ECHO_CONTEXT_BUDGET_CHARS", 120000))
    CONTEXT_COMPRESSION_MODE = os.getenv(
        "ECHO_CONTEXT_COMPRESSION_MODE", "trim"
    ).strip().lower()
    if CONTEXT_COMPRESSION_MODE not in {"trim", "diagnose"}:
        CONTEXT_COMPRESSION_MODE = "trim"

    TOOL_DISCOVERY_MODE = os.getenv("ECHO_TOOL_DISCOVERY_MODE", "search").strip().lower()
    if TOOL_DISCOVERY_MODE not in {"search", "full"}:
        TOOL_DISCOVERY_MODE = "search"
    TOOL_DISCOVERY_MAX_RESULTS = _env_int(
        "ECHO_TOOL_DISCOVERY_MAX_RESULTS", 8, 1, 20
    )
    TOOL_DISCOVERY_MAX_QUERY_CHARS = _env_int(
        "ECHO_TOOL_DISCOVERY_MAX_QUERY_CHARS", 240, 1, 1000
    )
    TOOL_DISCOVERY_SESSION_CACHE_MAX = _env_int(
        "ECHO_TOOL_DISCOVERY_SESSION_CACHE_MAX", 12, 1, 50
    )

    # Phase-four tool execution safety. Compatibility remains an explicit rollback.
    TOOL_POLICY_MODE = os.getenv("ECHO_TOOL_POLICY_MODE", "enforce").strip().lower()
    if TOOL_POLICY_MODE not in {"enforce", "compatibility"}:
        TOOL_POLICY_MODE = "enforce"
    TOOL_CONFIRMATION_TIMEOUT_SECONDS = _env_int(
        "ECHO_TOOL_CONFIRMATION_TIMEOUT_SECONDS", 300, 15, 3600
    )

    LEGACY_DESKTOP_READ_TOOLS_ENABLED = _env_flag(
        "ECHO_LEGACY_DESKTOP_READ_TOOLS_ENABLED", False
    )

    # Phase-1 visual window control. Both switches must explicitly permit input.
    VISUAL_CONTROL_SINGLE_STEP_ENABLED = _env_flag(
        "ECHO_VISUAL_CONTROL_SINGLE_STEP_ENABLED", False
    )
    VISUAL_CONTROL_CONTINUOUS_ENABLED = _env_flag(
        "ECHO_VISUAL_CONTROL_CONTINUOUS_ENABLED", False
    )
    VISUAL_CONTROL_KILL_SWITCH = _env_flag(
        "ECHO_VISUAL_CONTROL_KILL_SWITCH", True
    )
    VISUAL_CONTROL_PROPOSAL_TTL_SECONDS = _env_int(
        "ECHO_VISUAL_CONTROL_PROPOSAL_TTL_SECONDS", 120, 15, 600
    )
    VISUAL_CONTROL_MAX_PENDING_PROPOSALS = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_PENDING_PROPOSALS", 32, 1, 100
    )
    VISUAL_CONTROL_MAX_ACTIONS_PER_BURST = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_ACTIONS_PER_BURST", 3, 1, 5
    )
    VISUAL_CONTROL_MAX_BURST_DURATION_MS = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_BURST_DURATION_MS", 1800, 100, 5000
    )
    VISUAL_CONTROL_MAX_KEY_HOLD_MS = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_KEY_HOLD_MS", 900, 50, 2000
    )
    VISUAL_CONTROL_MAX_CLICK_COUNT = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_CLICK_COUNT", 2, 1, 3
    )
    VISUAL_CONTROL_MAX_SCROLL_DISTANCE = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_SCROLL_DISTANCE", 6, 1, 20
    )
    VISUAL_CONTROL_MIN_CONFIDENCE_PERCENT = _env_int(
        "ECHO_VISUAL_CONTROL_MIN_CONFIDENCE_PERCENT", 72, 50, 95
    )
    VISUAL_CONTROL_SETTLE_MS = _env_int(
        "ECHO_VISUAL_CONTROL_SETTLE_MS", 600, 100, 3000
    )
    VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS = _env_int(
        "ECHO_VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS", 3, 1, 100
    )
    VISUAL_CONTROL_MAX_FRAME_EDGE = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_FRAME_EDGE", 1600, 480, 2560
    )
    VISUAL_CONTROL_MAX_OBJECTIVE_CHARS = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_OBJECTIVE_CHARS", 500, 40, 2000
    )
    VISUAL_CONTROL_MAX_RECENT_CONTEXT_ITEMS = _env_int(
        "ECHO_VISUAL_CONTROL_MAX_RECENT_CONTEXT_ITEMS", 3, 0, 8
    )
    VISUAL_CONTROL_ACTIVATION_TIMEOUT_MS = _env_int(
        "ECHO_VISUAL_CONTROL_ACTIVATION_TIMEOUT_MS", 1000, 100, 3000
    )
    VISUAL_CONTROL_LEASE_MAX_DURATION_SECONDS = _env_int(
        "ECHO_VISUAL_CONTROL_LEASE_MAX_DURATION_SECONDS", 120, 10, 600
    )
    VISUAL_CONTROL_LEASE_MAX_ACTIONS = _env_int(
        "ECHO_VISUAL_CONTROL_LEASE_MAX_ACTIONS", 20, 1, 100
    )
    VISUAL_CONTROL_LEASE_MAX_CYCLES = _env_int(
        "ECHO_VISUAL_CONTROL_LEASE_MAX_CYCLES", 20, 1, 100
    )
    VISUAL_CONTROL_LEASE_MAX_KEYS = _env_int(
        "ECHO_VISUAL_CONTROL_LEASE_MAX_KEYS", 12, 1, 20
    )
    VISUAL_CONTROL_LEASE_REQUEST_TTL_SECONDS = _env_int(
        "ECHO_VISUAL_CONTROL_LEASE_REQUEST_TTL_SECONDS", 120, 15, 600
    )
    VISUAL_CONTROL_SESSION_CADENCE_MS = _env_int(
        "ECHO_VISUAL_CONTROL_SESSION_CADENCE_MS", 800, 250, 5000
    )
    VISUAL_CONTROL_SESSION_MIN_CADENCE_MS = _env_int(
        "ECHO_VISUAL_CONTROL_SESSION_MIN_CADENCE_MS", 500, 250, 5000
    )
    VISUAL_CONTROL_SESSION_MAX_CADENCE_MS = _env_int(
        "ECHO_VISUAL_CONTROL_SESSION_MAX_CADENCE_MS", 3000, 500, 10000
    )
    VISUAL_CONTROL_SESSION_MAX_HISTORY = _env_int(
        "ECHO_VISUAL_CONTROL_SESSION_MAX_HISTORY", 12, 1, 50
    )
    VISUAL_CONTROL_SESSION_MAX_CONSECUTIVE_FAILURES = _env_int(
        "ECHO_VISUAL_CONTROL_SESSION_MAX_CONSECUTIVE_FAILURES", 2, 1, 5
    )

    # Phase-5A in-process one-shot task runtime.
    TASKS_ENABLED = _env_flag("ECHO_TASKS_ENABLED", True)
    TASK_MAX_WORKERS = _env_int("ECHO_TASK_MAX_WORKERS", 1, 1, 4)
    TASK_MAX_RETAINED = _env_int("ECHO_TASK_MAX_RETAINED", 100, 10, 500)
    TASK_MAX_TITLE_CHARS = _env_int("ECHO_TASK_MAX_TITLE_CHARS", 120, 20, 300)
    TASK_MAX_PROMPT_CHARS = _env_int("ECHO_TASK_MAX_PROMPT_CHARS", 8000, 200, 30000)
    TASK_MAX_RESULT_CHARS = _env_int("ECHO_TASK_MAX_RESULT_CHARS", 20000, 1000, 100000)
    TASK_MAX_ACTIVITY_CHARS = _env_int("ECHO_TASK_MAX_ACTIVITY_CHARS", 300, 80, 1000)
    TASK_CONTEXT_BUDGET_CHARS = _env_int(
        "ECHO_TASK_CONTEXT_BUDGET_CHARS", 60000, 8000, 200000
    )

    # Firecrawl public-web access
    FIRECRAWL_API_KEY = os.getenv("FIRECRAWL_API_KEY", "").strip()
    FIRECRAWL_API_URL = os.getenv("FIRECRAWL_API_URL", "https://api.firecrawl.dev").strip()
    FIRECRAWL_TIMEOUT_SECONDS = float(os.getenv("FIRECRAWL_TIMEOUT_SECONDS", 30))
    FIRECRAWL_MAX_SEARCH_RESULTS = int(os.getenv("FIRECRAWL_MAX_SEARCH_RESULTS", 8))
    FIRECRAWL_MAX_PAGE_CHARS = int(os.getenv("FIRECRAWL_MAX_PAGE_CHARS", 30000))

    STT_PROVIDER = os.getenv("STT_PROVIDER", "google")
    STT_LANGUAGE = os.getenv("STT_LANGUAGE", "zh-CN")
    STT_API_KEY = os.getenv("STT_API_KEY", PRIMARY_API_KEY)
    STT_BASE_URL = os.getenv("STT_BASE_URL", PRIMARY_BASE_URL)
    STT_OPENAI_MODEL = os.getenv("STT_OPENAI_MODEL", "whisper-1")
    
    # 动态加载 System Prompt
    SYSTEM_PROMPT = load_system_prompt()

    # UI 设置
    APP_TITLE = "Echo - AI Assistant MVP"
    USER_AVATAR = "👤"  # 使用 Emoji
    ECHO_AVATAR = "🤖"  # 使用 Emoji

config = Config()
