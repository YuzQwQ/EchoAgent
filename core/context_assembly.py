from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, Iterable, List, Mapping, Sequence


class ContextSource(str, Enum):
    SESSION = "session"
    MEMORY = "memory"
    KNOWLEDGE = "knowledge"
    SKILL = "skill"
    POLICY = "policy"


SOURCE_INSERTION_ORDER = (
    ContextSource.MEMORY,
    ContextSource.KNOWLEDGE,
    ContextSource.SKILL,
    ContextSource.POLICY,
)


@dataclass(frozen=True)
class ContextSourceDiagnostics:
    message_count: int
    char_count: int
    approximate_tokens: int

    def to_dict(self) -> Dict[str, int]:
        return {
            "message_count": self.message_count,
            "char_count": self.char_count,
            "approximate_tokens": self.approximate_tokens,
        }


@dataclass(frozen=True)
class ContextAssemblyDiagnostics:
    assembly_mode: str
    message_count: int
    char_count: int
    approximate_tokens: int
    budget_chars: int
    over_budget: bool
    original_char_count: int
    compressed: bool
    removed_message_count: int
    removed_char_count: int
    removed_by_source: Mapping[str, int]
    sources: Mapping[str, ContextSourceDiagnostics]

    def to_trace_fields(self) -> Dict[str, Any]:
        return {
            "assembly_mode": self.assembly_mode,
            "message_count": self.message_count,
            "char_count": self.char_count,
            "approximate_tokens": self.approximate_tokens,
            "budget_chars": self.budget_chars,
            "over_budget": self.over_budget,
            "original_char_count": self.original_char_count,
            "compressed": self.compressed,
            "removed_message_count": self.removed_message_count,
            "removed_char_count": self.removed_char_count,
            "removed_by_source": dict(self.removed_by_source),
            "sources": {
                name: diagnostics.to_dict()
                for name, diagnostics in self.sources.items()
            },
        }


@dataclass(frozen=True)
class ContextAssemblyResult:
    messages: List[Dict[str, Any]]
    diagnostics: ContextAssemblyDiagnostics


class ContextAssembler:
    """Side-effect-free message ordering and bounded context diagnostics."""

    COMPRESSION_NOTICE_MAX_CHARS = 120

    def __init__(self, budget_chars: int = 120_000):
        if isinstance(budget_chars, bool) or not isinstance(budget_chars, int) or budget_chars <= 0:
            raise ValueError("budget_chars must be a positive integer")
        self.budget_chars = budget_chars

    def assemble(
        self,
        session_messages: Sequence[Mapping[str, Any]],
        *,
        memory_messages: Sequence[Mapping[str, Any]] = (),
        knowledge_messages: Sequence[Mapping[str, Any]] = (),
        skill_messages: Sequence[Mapping[str, Any]] = (),
        policy_messages: Sequence[Mapping[str, Any]] = (),
        assembly_mode: str = "new",
        compression_mode: str = "diagnose",
    ) -> ContextAssemblyResult:
        sources = self._source_map(
            session_messages=session_messages,
            memory_messages=memory_messages,
            knowledge_messages=knowledge_messages,
            skill_messages=skill_messages,
            policy_messages=policy_messages,
        )
        if compression_mode not in {"diagnose", "trim"}:
            raise ValueError("compression_mode must be diagnose or trim")
        original_messages = self._assemble_sources(sources)
        original_char_count = self._message_chars(original_messages)
        removed_by_source = {source.value: 0 for source in ContextSource}
        removed_char_count = 0
        if compression_mode == "trim" and original_char_count > self.budget_chars:
            sources, removed_by_source, removed_char_count = self._trim_sources(sources)
        messages = self._assemble_sources(sources)
        return ContextAssemblyResult(
            messages=messages,
            diagnostics=self._diagnose(
                messages,
                sources,
                assembly_mode,
                original_char_count=original_char_count,
                removed_by_source=removed_by_source,
                removed_char_count=removed_char_count,
            ),
        )

    def diagnose_existing(
        self,
        messages: Sequence[Mapping[str, Any]],
        *,
        session_messages: Sequence[Mapping[str, Any]],
        memory_messages: Sequence[Mapping[str, Any]] = (),
        knowledge_messages: Sequence[Mapping[str, Any]] = (),
        skill_messages: Sequence[Mapping[str, Any]] = (),
        policy_messages: Sequence[Mapping[str, Any]] = (),
        assembly_mode: str = "legacy",
    ) -> ContextAssemblyResult:
        sources = self._source_map(
            session_messages=session_messages,
            memory_messages=memory_messages,
            knowledge_messages=knowledge_messages,
            skill_messages=skill_messages,
            policy_messages=policy_messages,
        )
        copied_messages = deepcopy(list(messages))
        return ContextAssemblyResult(
            messages=copied_messages,
            diagnostics=self._diagnose(
                copied_messages,
                sources,
                assembly_mode,
                original_char_count=self._message_chars(copied_messages),
                removed_by_source={source.value: 0 for source in ContextSource},
                removed_char_count=0,
            ),
        )

    def _assemble_sources(
        self,
        sources: Mapping[ContextSource, Sequence[Mapping[str, Any]]],
    ) -> List[Dict[str, Any]]:
        messages = deepcopy(list(sources[ContextSource.SESSION]))
        insertion_index = len(messages)
        if messages and messages[-1].get("role") == "user":
            insertion_index -= 1
        inserted = []
        for source in SOURCE_INSERTION_ORDER:
            inserted.extend(deepcopy(list(sources[source])))
        messages[insertion_index:insertion_index] = inserted
        return messages

    def _trim_sources(
        self,
        source_map: Mapping[ContextSource, Sequence[Mapping[str, Any]]],
    ):
        sources = {
            source: deepcopy(list(source_map.get(source, ())))
            for source in ContextSource
        }
        removed_by_source = {source.value: 0 for source in ContextSource}
        removed_char_count = 0
        target = max(1, self.budget_chars - self.COMPRESSION_NOTICE_MAX_CHARS)

        def remove_indices(source: ContextSource, indices: Sequence[int]):
            nonlocal removed_char_count
            selected = [sources[source][index] for index in indices]
            removed_char_count += self._message_chars(selected)
            removed_by_source[source.value] += len(selected)
            for index in sorted(indices, reverse=True):
                del sources[source][index]

        while self._message_chars(self._assemble_sources(sources)) > target:
            groups = self._session_removal_groups(sources[ContextSource.SESSION])
            if not groups:
                break
            remove_indices(ContextSource.SESSION, groups[0])

        for source in (ContextSource.MEMORY, ContextSource.SKILL, ContextSource.KNOWLEDGE):
            while (
                sources[source]
                and self._message_chars(self._assemble_sources(sources)) > target
            ):
                remove_indices(source, [0])

        removed_count = sum(removed_by_source.values())
        if removed_count:
            notice = (
                f"【上下文预算】已省略 {removed_count} 条较早或可选上下文；"
                "需要旧对话细节时请使用会话检索工具。"
            )[: self.COMPRESSION_NOTICE_MAX_CHARS]
            sources[ContextSource.POLICY].append({"role": "system", "content": notice})
        return sources, removed_by_source, removed_char_count

    def _session_removal_groups(
        self,
        messages: Sequence[Mapping[str, Any]],
    ) -> List[List[int]]:
        protected = set()
        if messages:
            protected.add(0)
        for index, message in enumerate(messages):
            if message.get("role") == "system" or message.get("role") == "tool":
                protected.add(index)
            if message.get("tool_calls"):
                protected.add(index)
        for index in range(len(messages) - 1, -1, -1):
            if messages[index].get("role") == "user":
                protected.add(index)
                break

        groups: List[List[int]] = []
        current: List[int] = []
        for index, message in enumerate(messages):
            if index in protected:
                if current:
                    groups.append(current)
                    current = []
                continue
            if message.get("role") == "user" and current:
                groups.append(current)
                current = []
            current.append(index)
        if current:
            groups.append(current)
        return groups

    def _source_map(
        self,
        *,
        session_messages: Sequence[Mapping[str, Any]],
        memory_messages: Sequence[Mapping[str, Any]],
        knowledge_messages: Sequence[Mapping[str, Any]],
        skill_messages: Sequence[Mapping[str, Any]],
        policy_messages: Sequence[Mapping[str, Any]],
    ) -> Dict[ContextSource, List[Dict[str, Any]]]:
        return {
            ContextSource.SESSION: deepcopy(list(session_messages)),
            ContextSource.MEMORY: deepcopy(list(memory_messages)),
            ContextSource.KNOWLEDGE: deepcopy(list(knowledge_messages)),
            ContextSource.SKILL: deepcopy(list(skill_messages)),
            ContextSource.POLICY: deepcopy(list(policy_messages)),
        }

    def _diagnose(
        self,
        messages: Sequence[Mapping[str, Any]],
        sources: Mapping[ContextSource, Sequence[Mapping[str, Any]]],
        assembly_mode: str,
        *,
        original_char_count: int,
        removed_by_source: Mapping[str, int],
        removed_char_count: int,
    ) -> ContextAssemblyDiagnostics:
        source_diagnostics = {}
        for source in ContextSource:
            source_messages = sources.get(source, ())
            char_count = self._message_chars(source_messages)
            source_diagnostics[source.value] = ContextSourceDiagnostics(
                message_count=len(source_messages),
                char_count=char_count,
                approximate_tokens=self._approximate_tokens(char_count),
            )

        total_chars = self._message_chars(messages)
        return ContextAssemblyDiagnostics(
            assembly_mode=str(assembly_mode),
            message_count=len(messages),
            char_count=total_chars,
            approximate_tokens=self._approximate_tokens(total_chars),
            budget_chars=self.budget_chars,
            over_budget=total_chars > self.budget_chars,
            original_char_count=original_char_count,
            compressed=sum(removed_by_source.values()) > 0,
            removed_message_count=sum(removed_by_source.values()),
            removed_char_count=removed_char_count,
            removed_by_source=dict(removed_by_source),
            sources=source_diagnostics,
        )

    def _message_chars(self, messages: Iterable[Mapping[str, Any]]) -> int:
        return sum(len(str(message.get("content", ""))) for message in messages)

    def _approximate_tokens(self, char_count: int) -> int:
        return (char_count + 3) // 4 if char_count else 0
