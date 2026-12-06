from __future__ import annotations

import atexit
import copy
import re
import threading
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Callable, Dict, Optional

from config import config
from core.agent import EchoAgent
from core.runtime import agent_execution, ExecutionCancelled
from core.service_errors import ServiceError
from core.memory import InMemoryMemoryManager
from core.tools.base import RuntimeMode
from core.tools.confirmation import ConfirmationLookupError


class TaskStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_CONFIRMATION = "waiting_confirmation"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


TERMINAL_TASK_STATUSES = {
    TaskStatus.COMPLETED,
    TaskStatus.FAILED,
    TaskStatus.CANCELLED,
}


class TaskError(ValueError):
    def __init__(self, error_type: str, message: str, status_code: int = 400):
        super().__init__(message)
        self.error_type = error_type
        self.status_code = status_code


def _timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


@dataclass
class TaskRecord:
    id: str
    title: str
    prompt: str
    status: TaskStatus
    created_at: str
    updated_at: str
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    result: str = ""
    result_truncated: bool = False
    error: str = ""
    error_type: Optional[str] = None
    activity: str = "等待执行"
    confirmation: Optional[Dict[str, Any]] = None
    cancel_requested: bool = False

    def snapshot(self, include_prompt: bool = False) -> Dict[str, Any]:
        payload = {
            "id": self.id,
            "title": self.title,
            "status": self.status.value,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "prompt_preview": self.prompt[:500] + ("..." if len(self.prompt) > 500 else ""),
            "result": self.result,
            "result_truncated": self.result_truncated,
            "error": self.error,
            "error_type": self.error_type,
            "activity": self.activity,
            "confirmation": copy.deepcopy(self.confirmation),
            "cancel_requested": self.cancel_requested,
        }
        if include_prompt:
            payload["prompt"] = self.prompt
        return payload


@dataclass
class _TaskExecution:
    owner_id: str
    agent: Optional[EchoAgent] = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    future: Optional[Future] = None


def build_task_agent() -> EchoAgent:
    return EchoAgent(
        memory=InMemoryMemoryManager(),
        runtime_mode=RuntimeMode.BACKGROUND,
        context_budget_chars=config.TASK_CONTEXT_BUDGET_CHARS,
    )


def _sanitize_error(value: Any) -> str:
    text = str(value or "")
    text = re.sub(
        r"(?i)\b(api[_-]?key|access[_-]?token|authorization|password|secret)\b"
        r"(\s*[:=]\s*)([^\s,;]+)",
        r"\1\2[redacted]",
        text,
    )
    text = re.sub(r"(?i)\bbearer\s+[^\s,;]+", "Bearer [redacted]", text)
    return re.sub(r"\b(?:sk|fc)-[A-Za-z0-9_-]{8,}\b", "[redacted]", text)


class TaskManager:
    def __init__(
        self,
        agent_factory: Callable[[], EchoAgent] = build_task_agent,
        *,
        enabled: Optional[bool] = None,
        max_workers: Optional[int] = None,
        max_retained: Optional[int] = None,
        max_title_chars: Optional[int] = None,
        max_prompt_chars: Optional[int] = None,
        max_result_chars: Optional[int] = None,
        max_activity_chars: Optional[int] = None,
    ):
        self.enabled = config.TASKS_ENABLED if enabled is None else bool(enabled)
        self.max_retained = max_retained or config.TASK_MAX_RETAINED
        self.max_title_chars = max_title_chars or config.TASK_MAX_TITLE_CHARS
        self.max_prompt_chars = max_prompt_chars or config.TASK_MAX_PROMPT_CHARS
        self.max_result_chars = max_result_chars or config.TASK_MAX_RESULT_CHARS
        self.max_activity_chars = max_activity_chars or config.TASK_MAX_ACTIVITY_CHARS
        self._agent_factory = agent_factory
        self._lock = threading.RLock()
        self._records: Dict[str, TaskRecord] = {}
        self._executions: Dict[str, _TaskExecution] = {}
        self._shutdown = False
        self._executor = ThreadPoolExecutor(
            max_workers=max_workers or config.TASK_MAX_WORKERS,
            thread_name_prefix="echo-task",
        )
        atexit.register(self.shutdown)

    def _require_enabled(self):
        if not self.enabled:
            raise TaskError("tasks_disabled", "后台任务功能当前未启用", 503)
        if self._shutdown:
            raise TaskError("task_manager_shutdown", "后台任务运行时已经停止", 503)

    def _get_locked(self, task_id: str) -> TaskRecord:
        record = self._records.get(task_id)
        if record is None:
            raise TaskError("task_not_found", "任务不存在", 404)
        return record

    def _touch_locked(self, record: TaskRecord):
        record.updated_at = _timestamp()

    def _bounded(self, value: Any, limit: int) -> str:
        text = str(value or "").strip()
        if len(text) <= limit:
            return text
        return text[: max(0, limit - 3)] + "..."

    def _evict_terminal_locked(self):
        while len(self._records) >= self.max_retained:
            candidates = [
                record
                for record in self._records.values()
                if record.status in TERMINAL_TASK_STATUSES
            ]
            if not candidates:
                raise TaskError(
                    "task_capacity_reached",
                    "当前活动任务已达到保留上限，请等待或取消已有任务",
                    409,
                )
            oldest = min(candidates, key=lambda record: (record.updated_at, record.id))
            self._records.pop(oldest.id, None)
            self._executions.pop(oldest.id, None)

    def create_task(self, prompt: str, title: Optional[str] = None) -> Dict[str, Any]:
        self._require_enabled()
        normalized_prompt = str(prompt or "").strip()
        if not normalized_prompt:
            raise TaskError("invalid_task_prompt", "任务内容不能为空")
        if len(normalized_prompt) > self.max_prompt_chars:
            raise TaskError(
                "task_prompt_too_long",
                f"任务内容不能超过 {self.max_prompt_chars} 个字符",
            )
        normalized_title = str(title or "").strip()
        if normalized_title and len(normalized_title) > self.max_title_chars:
            raise TaskError(
                "task_title_too_long",
                f"任务标题不能超过 {self.max_title_chars} 个字符",
            )
        if not normalized_title:
            normalized_title = normalized_prompt.splitlines()[0][: self.max_title_chars]

        task_id = f"task_{uuid.uuid4().hex[:20]}"
        now = _timestamp()
        with self._lock:
            self._evict_terminal_locked()
            record = TaskRecord(
                id=task_id,
                title=normalized_title,
                prompt=normalized_prompt,
                status=TaskStatus.QUEUED,
                created_at=now,
                updated_at=now,
            )
            execution = _TaskExecution(owner_id=f"task:{task_id}")
            self._records[task_id] = record
            self._executions[task_id] = execution
            try:
                execution.future = self._executor.submit(self._run_task, task_id)
            except Exception as error:
                self._records.pop(task_id, None)
                self._executions.pop(task_id, None)
                raise TaskError("task_submit_failed", str(error), 503) from error
            return record.snapshot(include_prompt=True)

    def list_tasks(self) -> list[Dict[str, Any]]:
        self._require_enabled()
        with self._lock:
            records = sorted(
                self._records.values(),
                key=lambda record: (record.updated_at, record.id),
                reverse=True,
            )
            return [record.snapshot() for record in records]

    def get_task(self, task_id: str) -> Dict[str, Any]:
        self._require_enabled()
        with self._lock:
            return self._get_locked(task_id).snapshot(include_prompt=True)

    def _event_sink(self, task_id: str, event: Dict[str, Any]):
        pending_to_cancel = None
        with self._lock:
            record = self._records.get(task_id)
            execution = self._executions.get(task_id)
            if record is None or execution is None:
                return
            if record.status == TaskStatus.CANCELLED:
                if event.get("type") == "tool_confirmation_required":
                    pending_to_cancel = execution.owner_id
            elif event.get("type") == "tool_confirmation_required":
                record.confirmation = {
                    key: copy.deepcopy(event.get(key))
                    for key in (
                        "confirmation_id",
                        "tool",
                        "action",
                        "risk_level",
                        "access",
                        "target",
                        "message",
                        "expires_at",
                    )
                    if event.get(key) is not None
                }
                # Mark waiting only after the generator has released its Agent.
                record.activity = self._bounded(
                    event.get("message") or "等待工具确认",
                    self.max_activity_chars,
                )
            elif event.get("type") == "trace_event":
                message = event.get("message") or event.get("event")
                if message:
                    record.activity = self._bounded(message, self.max_activity_chars)
            self._touch_locked(record)
        if pending_to_cancel:
            agent = execution.agent
            if agent is not None:
                agent.cancel_pending_confirmations(pending_to_cancel)

    def _begin_running(self, task_id: str) -> Optional[_TaskExecution]:
        with self._lock:
            record = self._records.get(task_id)
            execution = self._executions.get(task_id)
            if record is None or execution is None or execution.cancel_event.is_set():
                return None
            if record.status != TaskStatus.QUEUED:
                return None
            record.status = TaskStatus.RUNNING
            record.started_at = record.started_at or _timestamp()
            record.activity = "正在运行"
            record.confirmation = None
            self._touch_locked(record)
            return execution

    def _run_task(self, task_id: str):
        execution = self._begin_running(task_id)
        if execution is None:
            return
        with self._lock:
            prompt = self._records[task_id].prompt
        try:
            agent = self._agent_factory()
            with self._lock:
                record = self._records.get(task_id)
                if (
                    record is None
                    or record.status == TaskStatus.CANCELLED
                    or execution.cancel_event.is_set()
                ):
                    return
                execution.agent = agent
            with agent_execution(agent, execution.cancel_event):
                chunks = agent.chat(
                    prompt,
                    allow_behavior_memory=False,
                    allow_l0=False,
                    event_sink=lambda event: self._event_sink(task_id, event),
                    confirmation_owner=execution.owner_id,
                )
                self._consume_output(task_id, execution, chunks)
        except ExecutionCancelled:
            return
        except ServiceError as error:
            self._fail_task(task_id, error, error.error_type)
        except Exception as error:
            error_type = (
                "task_execution_failed"
                if execution.agent is not None
                else "task_agent_initialization_failed"
            )
            self._fail_task(task_id, error, error_type)

    def _resume_task(self, task_id: str, confirmation_id: str, approved: bool):
        execution = self._begin_running(task_id)
        if execution is None:
            return
        agent = execution.agent
        if agent is None:
            self._fail_task(
                task_id,
                RuntimeError("任务 Agent 不可用"),
                "task_agent_unavailable",
            )
            return
        try:
            with agent_execution(agent, execution.cancel_event):
                chunks = agent.resolve_tool_confirmation(
                    confirmation_id,
                    approved,
                    execution.owner_id,
                    event_sink=lambda event: self._event_sink(task_id, event),
                )
                self._consume_output(task_id, execution, chunks)
        except ExecutionCancelled:
            return
        except ConfirmationLookupError as error:
            self._fail_task(task_id, error, error.error_type)
        except ServiceError as error:
            self._fail_task(task_id, error, error.error_type)
        except Exception as error:
            self._fail_task(task_id, error, "task_confirmation_resume_failed")

    def _consume_output(self, task_id: str, execution: _TaskExecution, chunks):
        parts = []
        total = 0
        truncated = False
        for chunk in chunks:
            if execution.cancel_event.is_set():
                return
            text = str(chunk or "")
            remaining = self.max_result_chars - total
            if remaining > 0:
                parts.append(text[:remaining])
                total += min(len(text), remaining)
            if len(text) > remaining:
                truncated = True
        with self._lock:
            record = self._records.get(task_id)
            if record is None or record.status == TaskStatus.CANCELLED:
                return
            agent = execution.agent
            if agent is not None and agent.has_pending_confirmation(execution.owner_id):
                record.status = TaskStatus.WAITING_CONFIRMATION
                record.activity = record.activity or "等待工具确认"
                self._touch_locked(record)
                return
            result = "".join(parts).strip()
            if not result:
                record.status = TaskStatus.FAILED
                record.error_type = "empty_task_result"
                record.error = "任务没有生成可显示结果"
                record.activity = record.error
            else:
                record.status = TaskStatus.COMPLETED
                record.result = result
                record.result_truncated = truncated
                record.activity = "任务已完成"
            record.completed_at = _timestamp()
            record.confirmation = None
            self._touch_locked(record)

    def _fail_task(self, task_id: str, error: Exception, error_type: str):
        with self._lock:
            record = self._records.get(task_id)
            if record is None or record.status == TaskStatus.CANCELLED:
                return
            record.status = TaskStatus.FAILED
            record.error_type = error_type
            record.error = self._bounded(
                _sanitize_error(error),
                self.max_activity_chars,
            )
            record.activity = record.error or "任务执行失败"
            record.completed_at = _timestamp()
            record.confirmation = None
            self._touch_locked(record)

    def cancel_task(self, task_id: str) -> Dict[str, Any]:
        self._require_enabled()
        with self._lock:
            record = self._get_locked(task_id)
            if record.status in TERMINAL_TASK_STATUSES:
                return record.snapshot(include_prompt=True)
            execution = self._executions[task_id]
            record.status = TaskStatus.CANCELLED
            record.cancel_requested = True
            record.activity = "任务已取消"
            record.completed_at = _timestamp()
            record.confirmation = None
            self._touch_locked(record)
            execution.cancel_event.set()
            future = execution.future
            owner_id = execution.owner_id
            snapshot = record.snapshot(include_prompt=True)
        agent = execution.agent
        if agent is not None:
            agent.cancel_pending_confirmations(owner_id)
        if future is not None:
            future.cancel()
        return snapshot

    def resolve_confirmation(
        self,
        task_id: str,
        confirmation_id: str,
        approved: bool,
    ) -> Dict[str, Any]:
        self._require_enabled()
        with self._lock:
            record = self._get_locked(task_id)
            if record.status != TaskStatus.WAITING_CONFIRMATION or not record.confirmation:
                raise TaskError(
                    "task_not_waiting_confirmation",
                    "任务当前不在等待确认状态",
                    409,
                )
            expected = record.confirmation.get("confirmation_id")
            if not isinstance(confirmation_id, str) or confirmation_id != expected:
                raise TaskError(
                    "task_confirmation_mismatch",
                    "确认标识与当前任务不匹配",
                    409,
                )
            execution = self._executions[task_id]
            if execution.agent is None:
                raise TaskError(
                    "task_agent_unavailable",
                    "任务 Agent 不可用",
                    409,
                )
            record.status = TaskStatus.QUEUED
            record.activity = "确认已提交，等待恢复"
            record.confirmation = None
            self._touch_locked(record)
            try:
                execution.future = self._executor.submit(
                    self._resume_task,
                    task_id,
                    confirmation_id,
                    bool(approved),
                )
            except Exception as error:
                record.status = TaskStatus.FAILED
                record.error_type = "task_resume_submit_failed"
                record.error = self._bounded(
                    _sanitize_error(error),
                    self.max_activity_chars,
                )
                record.completed_at = _timestamp()
                self._touch_locked(record)
            return record.snapshot(include_prompt=True)

    def shutdown(self):
        with self._lock:
            if self._shutdown:
                return
            self._shutdown = True
            active = []
            for record in self._records.values():
                if record.status in TERMINAL_TASK_STATUSES:
                    continue
                execution = self._executions.get(record.id)
                if execution is None:
                    continue
                record.status = TaskStatus.CANCELLED
                record.cancel_requested = True
                record.activity = "任务已取消"
                record.completed_at = _timestamp()
                record.confirmation = None
                self._touch_locked(record)
                execution.cancel_event.set()
                active.append(execution)
        for execution in active:
            if execution.agent is not None:
                execution.agent.cancel_pending_confirmations(execution.owner_id)
            if execution.future is not None:
                execution.future.cancel()
        self._executor.shutdown(wait=False, cancel_futures=True)
