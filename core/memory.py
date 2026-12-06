import json
import os
import time
import threading
import atexit
import copy
import uuid
from typing import List, Dict, Any
from config import config, load_system_prompt
from core.retrieval import bounded_snippet, clamp_limit, lexical_score, normalize_query

class MemoryManager:
    def __init__(self, file_path: str | None = None):
        self.file_path = file_path or config.HISTORY_FILE
        self._legacy_file_path = config.LEGACY_HISTORY_FILE
        self._history_dir = os.path.dirname(self.file_path)
        self._max_files = config.HISTORY_MAX_FILES
        self._max_bytes = config.HISTORY_MAX_FILE_MB * 1024 * 1024
        self._cache_data = None
        self._dirty = False
        self._write_counter = 0
        self._last_flush = time.time()
        self._flush_every = 5
        self._flush_interval = 2.0
        self._lock = threading.Lock()
        self._summary_generation_lock = threading.Lock()
        self._summary_epoch = 0
        self._migrate_legacy_history_if_needed()
        self._ensure_file_exists()
        atexit.register(self.flush)

    def _default_data(self) -> Dict[str, Any]:
        return {
            "summary": "",
            "messages": [],
            "archived_messages": [],
            "behavior_fragments": [],
            "memory_layers": {
                "L0_observe": [],
                "L1_behavior": [],
                "L2_context": [],
                "L3_knowledge": [],
                "L4_profile": []
            },
            "memory_meta": {
                "cooldown": {
                    "last_ref_id": "",
                    "last_ref_turn": 0
                },
                "turn": 0
            }
        }

    def _safe_load_json(self, path: str) -> Dict[str, Any] | None:
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return self._normalize_data(json.load(f))
        except Exception:
            return None

    def _looks_empty(self, data: Dict[str, Any] | None) -> bool:
        if not data:
            return True
        if data.get("summary"):
            return False
        if data.get("messages"):
            return False
        if data.get("archived_messages"):
            return False
        memory_layers = data.get("memory_layers") or {}
        return not any(memory_layers.get(layer_name) for layer_name in memory_layers)

    def _migrate_legacy_history_if_needed(self):
        legacy_path = self._legacy_file_path
        if not legacy_path or os.path.abspath(legacy_path) == os.path.abspath(self.file_path):
            return
        if not os.path.exists(legacy_path):
            return

        current_data = self._safe_load_json(self.file_path) if os.path.exists(self.file_path) else None
        legacy_data = self._safe_load_json(legacy_path)
        if not legacy_data or not self._looks_empty(current_data):
            return

        if self._history_dir and not os.path.exists(self._history_dir):
            os.makedirs(self._history_dir, exist_ok=True)
        self._write_to_disk(legacy_data, allow_rotate=False)

    def _ensure_file_exists(self):
        """确保存储文件存在"""
        if self._history_dir and not os.path.exists(self._history_dir):
            os.makedirs(self._history_dir, exist_ok=True)
        if not os.path.exists(self.file_path):
            self._write_to_disk(self._default_data(), allow_rotate=False)
        else:
            self._rotate_if_needed(self._load_from_disk())

    def _normalize_data(self, data: Dict[str, Any]) -> Dict[str, Any]:
        base = self._default_data()
        if isinstance(data, list):
            base["messages"] = data
            return base
        if "summary" not in data:
            data["summary"] = ""
        if "messages" not in data:
            data["messages"] = []
        if "archived_messages" not in data or not isinstance(data["archived_messages"], list):
            data["archived_messages"] = []
        if "behavior_fragments" not in data:
            data["behavior_fragments"] = []
        if "memory_layers" not in data:
            data["memory_layers"] = base["memory_layers"]
        for name, default in base["memory_layers"].items():
            data["memory_layers"].setdefault(name, default)
        if "memory_meta" not in data:
            data["memory_meta"] = base["memory_meta"]
        if "cooldown" not in data["memory_meta"]:
            data["memory_meta"]["cooldown"] = base["memory_meta"]["cooldown"]
        if "turn" not in data["memory_meta"]:
            data["memory_meta"]["turn"] = 0
        if data["behavior_fragments"] and not data["memory_layers"]["L1_behavior"]:
            data["memory_layers"]["L1_behavior"] = data["behavior_fragments"]
        return data

    def _load_from_disk(self) -> Dict[str, Any]:
        try:
            with open(self.file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return self._normalize_data(data)
        except (json.JSONDecodeError, FileNotFoundError):
            return self._default_data()

    def _write_to_disk(self, data: Dict[str, Any], allow_rotate: bool = True):
        try:
            with open(self.file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            if allow_rotate:
                self._rotate_if_needed(data)
        except Exception as e:
            print(f"Error saving history: {e}")

    def _rotate_if_needed(self, data: Dict[str, Any]):
        if self._max_bytes <= 0:
            return
        try:
            if os.path.getsize(self.file_path) <= self._max_bytes:
                return
        except Exception:
            return
        self._archive_and_reset(data)

    def _archive_and_reset(self, data: Dict[str, Any]):
        self._summary_epoch += 1
        base, ext = os.path.splitext(self.file_path)
        suffix = ext if ext else ".json"
        timestamp = time.strftime("%Y%m%d-%H%M%S")
        archive_path = f"{base}.{timestamp}{suffix}"
        try:
            if os.path.exists(self.file_path):
                os.replace(self.file_path, archive_path)
        except Exception as e:
            print(f"Error archiving history: {e}")
        reduced = self._default_data()
        reduced["summary"] = data.get("summary", "")
        self._write_to_disk(reduced, allow_rotate=False)
        self._cache_data = reduced
        self._trim_archives()

    def _trim_archives(self):
        if self._max_files <= 0 or not self._history_dir or not os.path.isdir(self._history_dir):
            return
        base = os.path.basename(self.file_path)
        prefix = os.path.splitext(base)[0] + "."
        candidates = []
        for name in os.listdir(self._history_dir):
            if name == base:
                continue
            if name.startswith(prefix) and name.endswith(".json"):
                full = os.path.join(self._history_dir, name)
                try:
                    candidates.append((os.path.getmtime(full), full))
                except Exception:
                    continue
        candidates.sort(key=lambda item: item[0], reverse=True)
        for _, path in candidates[self._max_files:]:
            try:
                os.remove(path)
            except Exception:
                continue

    def _maybe_flush(self):
        if not self._dirty:
            return
        now = time.time()
        if self._write_counter >= self._flush_every or (now - self._last_flush) >= self._flush_interval:
            self._write_to_disk(self._cache_data)
            self._dirty = False
            self._write_counter = 0
            self._last_flush = now

    def flush(self):
        with self._lock:
            if self._dirty and self._cache_data is not None:
                self._write_to_disk(self._cache_data)
                self._dirty = False
                self._write_counter = 0
                self._last_flush = time.time()

    def load_data(self) -> Dict[str, Any]:
        """加载完整数据（包含 summary 和 messages）"""
        with self._lock:
            if self._cache_data is None:
                self._cache_data = self._load_from_disk()
            return copy.deepcopy(self._cache_data)

    def save_data(self, data: Dict[str, Any], force: bool = False):
        """保存完整数据"""
        with self._lock:
            self._summary_epoch += 1
            self._cache_data = copy.deepcopy(data)
            self._dirty = True
            self._write_counter += 1
            if force:
                self._write_to_disk(self._cache_data)
                self._dirty = False
                self._write_counter = 0
                self._last_flush = time.time()
            else:
                self._maybe_flush()

    def _mutate_data(self, fn, force: bool = False):
        with self._lock:
            if self._cache_data is None:
                self._cache_data = self._load_from_disk()
            fn(self._cache_data)
            self._dirty = True
            self._write_counter += 1
            if force:
                self._write_to_disk(self._cache_data)
                self._dirty = False
                self._write_counter = 0
                self._last_flush = time.time()
            else:
                self._maybe_flush()

    def load_history(self) -> List[Dict[str, str]]:
        """获取消息列表（兼容旧接口）"""
        data = self.load_data()
        return data["messages"]
    
    def get_summary(self) -> str:
        """获取当前摘要"""
        data = self.load_data()
        return data.get("summary", "")

    def update_summary(self, new_summary: str):
        """更新摘要"""
        def mutate(data):
            self._summary_epoch += 1
            data["summary"] = new_summary
        self._mutate_data(mutate, force=True)

    def add_message(self, role: str, content: str):
        """添加一条新消息"""
        def mutate(data):
            data["messages"].append({"role": role, "content": content})
        self._mutate_data(mutate)

    def add_behavior_fragment(self, fragment: Dict[str, str], max_items: int = 20):
        self.add_l1_fragment(fragment, max_items=max_items)

    def get_behavior_fragments(self) -> List[Dict[str, str]]:
        return self.get_l1()

    def add_l0_observation(self, observation: Dict[str, Any], max_items: int = 60):
        def mutate(data):
            layer = data["memory_layers"]["L0_observe"]
            layer.append(observation)
            if len(layer) > max_items:
                layer[:] = layer[-max_items:]
        self._mutate_data(mutate)

    def get_l0(self) -> List[Dict[str, Any]]:
        data = self.load_data()
        return data["memory_layers"]["L0_observe"]

    def pop_l0_tail(self, count: int) -> List[Dict[str, Any]]:
        if count <= 0:
            return []
        removed = []
        def mutate(data):
            nonlocal removed
            layer = data["memory_layers"]["L0_observe"]
            removed = layer[-count:] if len(layer) >= count else layer[:]
            data["memory_layers"]["L0_observe"] = layer[:-count] if len(layer) > count else []
        self._mutate_data(mutate)
        return removed

    def pop_l0_head(self, count: int) -> List[Dict[str, Any]]:
        """Move older observations out of L0 while keeping recent perception."""
        removed = []
        def mutate(data):
            layer = data["memory_layers"]["L0_observe"]
            removed.extend(layer[:max(0, count)])
            del layer[:max(0, count)]
        self._mutate_data(mutate)
        return removed

    def add_l1_fragment(self, fragment: Dict[str, Any], max_items: int = 20):
        def mutate(data):
            layer = data["memory_layers"]["L1_behavior"]
            layer.append(fragment)
            if len(layer) > max_items:
                layer[:] = layer[-max_items:]
            data["behavior_fragments"] = layer
        self._mutate_data(mutate)

    def get_l1(self) -> List[Dict[str, Any]]:
        data = self.load_data()
        return data["memory_layers"]["L1_behavior"]

    def add_l2_event(self, event: Dict[str, Any], max_items: int = 50):
        def mutate(data):
            layer = data["memory_layers"]["L2_context"]
            layer.append(event)
            if len(layer) > max_items:
                layer[:] = layer[-max_items:]
        self._mutate_data(mutate)

    def get_l2(self) -> List[Dict[str, Any]]:
        data = self.load_data()
        return data["memory_layers"]["L2_context"]

    def increment_turn(self) -> int:
        current_turn = 0
        def mutate(data):
            nonlocal current_turn
            data["memory_meta"]["turn"] = data["memory_meta"].get("turn", 0) + 1
            current_turn = data["memory_meta"]["turn"]
        self._mutate_data(mutate)
        return current_turn

    def get_turn(self) -> int:
        data = self.load_data()
        return data["memory_meta"].get("turn", 0)

    def update_cooldown(self, ref_id: str, turn: int):
        def mutate(data):
            data["memory_meta"]["cooldown"]["last_ref_id"] = ref_id
            data["memory_meta"]["cooldown"]["last_ref_turn"] = turn
        self._mutate_data(mutate)

    def get_cooldown(self) -> Dict[str, Any]:
        data = self.load_data()
        return data["memory_meta"].get("cooldown", {"last_ref_id": "", "last_ref_turn": 0})

    def summary_snapshot(self, count: int, max_messages: int):
        """Select a prefix without removing it while the provider is running."""
        with self._lock:
            if self._cache_data is None:
                self._cache_data = self._load_from_disk()
            data = self._cache_data
            if len(data['messages']) <= max_messages:
                return None
            return (self._summary_epoch, data.get('summary', ''),
                    copy.deepcopy(data['messages'][:count]))

    def commit_summary(self, snapshot, new_summary: str) -> bool:
        if snapshot is None or not new_summary.strip():
            return False
        epoch, summary, prefix = snapshot
        with self._lock:
            data = self._cache_data
            if (not data or epoch != self._summary_epoch
                    or data.get('summary', '') != summary
                    or data['messages'][:len(prefix)] != prefix):
                return False
            self._archive_prefix(data, len(prefix))
            data['summary'] = new_summary.strip()
            self._summary_epoch += 1
            self._dirty = True
            self._write_to_disk(data)
            self._dirty = False
            self._write_counter = 0
            self._last_flush = time.time()
            return True

    def _archive_prefix(self, data, count):
        removed = data['messages'][:count]
        data['messages'] = data['messages'][count:]
        maximum = config.HISTORY_ARCHIVE_MAX_MESSAGES
        if maximum > 0:
            archived_at = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
            for message in removed:
                data['archived_messages'].append({
                    'id': f'hm_{uuid.uuid4().hex[:16]}',
                    'role': str(message.get('role', '')),
                    'content': str(message.get('content', '')),
                    'archived_at': archived_at,
                })
            data['archived_messages'][:] = data['archived_messages'][-maximum:]
        return removed

    def pop_oldest_messages(self, count: int = 1) -> List[Dict[str, str]]:
        """Archive and remove the oldest active messages for rolling summary."""
        removed = []
        def mutate(data):
            nonlocal removed
            if len(data["messages"]) < count:
                removed = []
                return
            self._summary_epoch += 1
            removed = self._archive_prefix(data, count)
        self._mutate_data(mutate, force=True)
        return removed

    def get_archived_messages(self) -> List[Dict[str, Any]]:
        return self.load_data().get("archived_messages", [])

    def search_conversation(self, query: str, limit: int = 5) -> List[Dict[str, Any]]:
        normalized_query = normalize_query(query, config.HISTORY_SEARCH_MAX_QUERY_CHARS)
        result_limit = clamp_limit(limit, 5, config.HISTORY_SEARCH_MAX_RESULTS)
        data = self.load_data()
        matches = []

        active = list(data.get("messages", []))
        if active and active[-1].get("role") == "user":
            active = active[:-1]
        for index, message in enumerate(active):
            content = str(message.get("content", ""))
            score = lexical_score(normalized_query, ((content, 5),))
            if score <= 0:
                continue
            snippet, truncated = bounded_snippet(
                content,
                config.HISTORY_SEARCH_MAX_SNIPPET_CHARS,
            )
            matches.append(
                {
                    "source": "active",
                    "source_ref": f"active:{index}",
                    "role": str(message.get("role", "")),
                    "snippet": snippet,
                    "truncated": truncated,
                    "score": score,
                }
            )

        for index, message in enumerate(data.get("archived_messages", [])):
            content = str(message.get("content", ""))
            score = lexical_score(normalized_query, ((content, 5),))
            if score <= 0:
                continue
            snippet, truncated = bounded_snippet(
                content,
                config.HISTORY_SEARCH_MAX_SNIPPET_CHARS,
            )
            source_id = str(message.get("id") or f"index-{index}")
            matches.append(
                {
                    "source": "archive",
                    "source_ref": f"archive:{source_id}",
                    "role": str(message.get("role", "")),
                    "snippet": snippet,
                    "truncated": truncated,
                    "score": score,
                    "archived_at": str(message.get("archived_at", "")),
                }
            )

        summary = str(data.get("summary", ""))
        summary_score = lexical_score(normalized_query, ((summary, 3),))
        if summary_score > 0:
            snippet, truncated = bounded_snippet(
                summary,
                config.HISTORY_SEARCH_MAX_SNIPPET_CHARS,
            )
            matches.append(
                {
                    "source": "summary",
                    "source_ref": "summary:current",
                    "role": "system",
                    "snippet": snippet,
                    "truncated": truncated,
                    "score": summary_score,
                }
            )

        source_rank = {"active": 0, "archive": 1, "summary": 2}
        matches.sort(
            key=lambda item: (
                -item["score"],
                source_rank.get(item["source"], 9),
                item["source_ref"],
            )
        )
        return matches[:result_limit]

    def get_context(self) -> List[Dict[str, str]]:
        """获取用于传给 LLM 的上下文"""
        data = self.load_data()
        messages = data["messages"]
        summary = data.get("summary", "")
        
        context = []
        
        # 1. System Prompt
        context.append({"role": "system", "content": load_system_prompt()})
        
        # 2. Summary
        if summary:
            context.append({"role": "system", "content": f"【摘要】{summary}"})
            
        # 3. Recent Messages (Max 10 rounds = 20 msgs)
        # 如果消息太多，只取最近 N 条
        max_msgs = config.MAX_HISTORY_ROUNDS * 2
        recent_messages = messages[-max_msgs:] if len(messages) > max_msgs else messages
        
        context.extend(recent_messages)
        
        return context

    def clear_history(self):
        """清空所有历史和摘要"""
        self.save_data(self._default_data(), force=True)


class InMemoryMemoryManager(MemoryManager):
    """MemoryManager-compatible session storage with no filesystem persistence."""

    def __init__(self):
        self.file_path = ":memory:"
        self._legacy_file_path = ""
        self._history_dir = ""
        self._max_files = 0
        self._max_bytes = 0
        self._cache_data = self._default_data()
        self._dirty = False
        self._write_counter = 0
        self._last_flush = time.time()
        self._flush_every = 5
        self._flush_interval = 2.0
        self._lock = threading.Lock()
        self._summary_generation_lock = threading.Lock()
        self._summary_epoch = 0

    def _load_from_disk(self) -> Dict[str, Any]:
        return self._default_data()

    def _write_to_disk(self, data: Dict[str, Any], allow_rotate: bool = True):
        return None

    def flush(self):
        with self._lock:
            self._dirty = False
            self._write_counter = 0
            self._last_flush = time.time()
