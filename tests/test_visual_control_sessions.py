import unittest
from unittest import mock
import io
import time
import threading

from config import config
from PIL import Image
from core.desktop_control.leases import (
    ControlLeaseScope,
    ControlLeaseStore,
    LeaseState,
    new_lease_request,
)
from core.desktop_control.models import (
    ActionBurst,
    ClientBounds,
    ControlValidationError,
    InputAction,
    VerificationOutcome,
    VisualActionDecision,
    WindowIdentity,
)
from core.desktop_control.input import FakeDesktopInputAdapter, process_input_lock_for_tests
from core.desktop_control.session import ControlSessionState, VisualWindowControlManager
from core.tools.base import (
    AccessCategory,
    BaseTool,
    RiskLevel,
    RuntimeMode,
    Toolset,
    build_tool_metadata,
)
from core.tools.policy import CompatibilityToolPolicy, EnforcingToolPolicy
from core.tools.base import ToolRegistry
from core.agent import EchoAgent
from core.tools.retrieval_tools import SearchToolsTool
from core.tools.visual_control_session_tools import (
    PauseVisualControlTool,
    ResumeVisualControlTool,
    StartVisualControlSessionTool,
    StopVisualControlTool,
    VisualControlStatusTool,
)
import json
import types


class _Clock:
    def __init__(self):
        self.value = 100.0

    def __call__(self):
        return self.value


class _ProtectedControlTool(BaseTool):
    def __init__(self):
        super().__init__(
            "protected_control",
            "Test protected control",
            build_tool_metadata(
                Toolset.WINDOWS,
                RiskLevel.HIGH,
                AccessCategory.CONTROL,
                requires_confirmation=True,
            ),
        )

    def execute(self, **kwargs):
        return None


class _LeaseConfirmationTool(_ProtectedControlTool):
    confirmation_event_type = "control_lease_confirmation_required"

    def __init__(self):
        super().__init__()
        self.name = "start_control"
        self.executed = []

    def prepare_confirmation(self, kwargs, owner_id):
        self.asserted_owner = owner_id
        return {
            "frozen_kwargs": {"request_id": "lease-request-1"},
            "preview": {
                "target": "Safe Game",
                "lease_request_id": "lease-request-1",
                "allowed_actions": ["click"],
                "allowed_keys": [],
                "allowed_buttons": ["left"],
                "duration_seconds": 30,
                "max_actions": 3,
                "max_cycles": 3,
                "cadence_ms": 500,
                "emergency_stop": "Stop revokes the lease before input",
                "message": "Approve bounded visual control",
            },
        }

    def execute(self, request_id=None, **kwargs):
        self.executed.append(request_id)
        return json.dumps({"ok": True, "message": "lease granted"})

    def to_dict(self):
        return {"type": "function", "function": {
            "name": self.name, "parameters": {"type": "object", "properties": {
                "request_id": {"type": "string"}}, "required": []}}}


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.schemas = []

    def chat_completion_with_tools(self, *args, **kwargs):
        self.schemas.append(
            [item["function"]["name"] for item in kwargs.get("tools") or []]
        )
        return self.responses.pop(0)


def _tool_response(name, arguments):
    return types.SimpleNamespace(
        content=None,
        tool_calls=[
            types.SimpleNamespace(
                id="call-1",
                type="function",
                function=types.SimpleNamespace(name=name, arguments=json.dumps(arguments)),
            )
        ],
    )


def _window(**updates):
    values = {
        "hwnd": 101,
        "process_id": 202,
        "title": "Safe Game",
        "client_bounds": ClientBounds(left=10, top=20, width=800, height=600),
        "visible": True,
        "minimized": False,
        "foreground": True,
        "dpi": 96,
        "dpi_scale": 1.0,
        "privilege_supported": True,
    }
    values.update(updates)
    return WindowIdentity(**values)


def _burst(button="left"):
    return ActionBurst(
        actions=(InputAction(type="click", x=0.5, y=0.5, button=button, clicks=1),)
    )


def _png(color):
    output = io.BytesIO()
    Image.new("RGB", (24, 18), color).save(output, "PNG")
    return output.getvalue()


class _Resolver:
    def __init__(self):
        self.target = _window()
        self.activations = 0

    def resolve(self, title):
        if title not in self.target.title:
            raise ControlValidationError("target_not_found", "missing")
        return self.target

    def revalidate(self, frozen, **kwargs):
        if self.target.hwnd != frozen.hwnd or self.target.process_id != frozen.process_id:
            raise ControlValidationError("target_identity_changed", "changed")
        if kwargs.get("require_foreground", True) and not self.target.foreground:
            raise ControlValidationError("target_not_foreground", "not foreground")
        return self.target

    def activate(self, frozen):
        self.activations += 1
        self.target = self.target.model_copy(update={"foreground": True})
        return True


class _NoFocusResolver(_Resolver):
    def activate(self, frozen):
        self.activations += 1
        return False


class _ClosedTargetResolver(_Resolver):
    def activate(self, frozen):
        raise ControlValidationError("target_closed", "closed during activation")


class _Capture:
    def __init__(self, frames):
        self.frames = list(frames)

    def capture_png(self, target, max_edge):
        if not self.frames:
            raise ControlValidationError("capture_failed", "no test frame")
        return self.frames.pop(0)


class _Grounding:
    def __init__(self, decisions, verification=None):
        self.decisions = list(decisions)
        self.verification = verification or VerificationOutcome(
            success=True,
            summary="Expected progress was visible",
            confidence=0.95,
            expected_change_observed=True,
        )
        self.active = 0
        self.max_active = 0
        self.propose_calls = []

    def propose(self, *args, **kwargs):
        self.propose_calls.append(kwargs)
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            return self.decisions.pop(0)
        finally:
            self.active -= 1

    def verify(self, *args, **kwargs):
        return self.verification


def _click_decision():
    return VisualActionDecision(
        scene_summary="A safe unrevealed tile is visible",
        action_burst=_burst(),
        expected_change="The tile reveals",
        confidence=0.95,
    )


def _pause_decision(reason="No safe action"):
    return VisualActionDecision(
        scene_summary="The scene is ambiguous",
        action_burst=None,
        expected_change="",
        confidence=0.4,
        pause_reason=reason,
    )


class _VisualSkillStore:
    def __init__(self, skills):
        self.skills = skills
        self.calls = []

    def match_approved_visual_skills(self, target_title, objective, **kwargs):
        self.calls.append((target_title, objective, kwargs))
        return self.skills


class _BlockingInputAdapter(FakeDesktopInputAdapter):
    def __init__(self):
        super().__init__()
        self.entered = threading.Event()

    def _execute_action(self, action, target, token):
        self.entered.set()
        if token.wait(1.0):
            raise ControlValidationError("cancelled", "cancelled during test input")
        super()._execute_action(action, target, token)


class ControlLeaseTests(unittest.TestCase):
    def _scope(self, **updates):
        values = {
            "owner_id": "owner-a",
            "target": _window(),
            "allowed_actions": ["click"],
            "allowed_buttons": ["left"],
            "allowed_keys": ["space"],
            "duration_seconds": 30,
            "max_actions": 3,
            "max_cycles": 3,
            "cadence_ms": 500,
        }
        values.update(updates)
        return ControlLeaseScope.build(**values)

    def test_scope_rejects_non_chat_and_server_limit_overflow(self):
        with self.assertRaisesRegex(ValueError, "chat mode"):
            self._scope(runtime_mode=RuntimeMode.BACKGROUND)
        with mock.patch.object(config, "VISUAL_CONTROL_LEASE_MAX_ACTIONS", 2):
            with self.assertRaisesRegex(ValueError, "server maximum"):
                self._scope(max_actions=3)
        with self.assertRaisesRegex(ControlValidationError, "mouse-button"):
            self._scope(allowed_buttons=None)
        with self.assertRaisesRegex(ControlValidationError, "key allowlist"):
            self._scope(
                allowed_actions=["key_press"],
                allowed_keys=None,
                allowed_buttons=[],
            )
        with mock.patch.object(config, "VISUAL_CONTROL_LEASE_MAX_KEYS", 1):
            with self.assertRaisesRegex(ControlValidationError, "displayable"):
                self._scope(
                    allowed_actions=["key_press"],
                    allowed_keys=["space", "enter"],
                    allowed_buttons=[],
                )

    def test_exact_scope_match_consumes_counts(self):
        clock = _Clock()
        store = ControlLeaseStore(clock)
        request = new_lease_request(scope=self._scope(), objective="Play safely", clock=clock)
        lease = store.grant(request)

        match = store.authorize(
            lease.lease_id,
            owner_id="owner-a",
            target=_window(foreground=False),
            runtime_mode="chat",
            burst=_burst(),
            consume=True,
        )

        self.assertTrue(match.allowed)
        self.assertEqual(2, lease.remaining_actions)
        self.assertEqual(2, lease.remaining_cycles)

    def test_owner_target_action_expiry_and_revocation_do_not_match(self):
        clock = _Clock()
        store = ControlLeaseStore(clock)
        lease = store.grant(
            new_lease_request(scope=self._scope(), objective="Play safely", clock=clock)
        )
        cases = [
            ({"owner_id": "owner-b", "target": _window(), "burst": _burst()}, "owner"),
            ({"owner_id": "owner-a", "target": _window(hwnd=999), "burst": _burst()}, "target"),
            ({"owner_id": "owner-a", "target": _window(), "burst": _burst("right")}, "scope"),
        ]
        for kwargs, expected in cases:
            with self.subTest(expected=expected):
                match = store.authorize(
                    lease.lease_id,
                    runtime_mode="chat",
                    **kwargs,
                )
                self.assertFalse(match.allowed)
                self.assertIn(expected, match.reason)

        clock.value = lease.expires_at
        self.assertEqual(LeaseState.EXPIRED, lease.refresh_state(clock()))
        expired = store.authorize(
            lease.lease_id,
            owner_id="owner-a",
            target=_window(),
            runtime_mode="chat",
            burst=_burst(),
        )
        self.assertFalse(expired.allowed)
        self.assertEqual("lease_expired", expired.reason)

        second = store.grant(
            new_lease_request(scope=self._scope(), objective="Again", clock=clock)
        )
        self.assertTrue(store.revoke(second.lease_id, owner_id="owner-a", reason="stopped"))
        self.assertEqual(LeaseState.REVOKED, second.state)

    def test_only_enforcing_policy_accepts_complete_lease_match(self):
        clock = _Clock()
        store = ControlLeaseStore(clock)
        lease = store.grant(
            new_lease_request(scope=self._scope(), objective="Play safely", clock=clock)
        )
        match = store.authorize(
            lease.lease_id,
            owner_id="owner-a",
            target=_window(),
            runtime_mode="chat",
            burst=_burst(),
        )
        tool = _ProtectedControlTool()

        enforcing = EnforcingToolPolicy().evaluate(
            tool, runtime_mode="chat", control_lease_match=match
        )
        compatibility = CompatibilityToolPolicy().evaluate(
            tool, runtime_mode="chat", control_lease_match=match
        )
        ordinary = EnforcingToolPolicy().evaluate(tool, runtime_mode="chat")

        self.assertTrue(enforcing.allowed)
        self.assertFalse(enforcing.requires_confirmation)
        self.assertEqual(lease.lease_id, enforcing.lease_id)
        self.assertFalse(compatibility.allowed)
        self.assertTrue(compatibility.requires_confirmation)
        self.assertFalse(ordinary.allowed)
        self.assertTrue(ordinary.requires_confirmation)

    def test_concurrent_consumption_cannot_exceed_remaining_scope(self):
        clock = _Clock()
        store = ControlLeaseStore(clock)
        lease = store.grant(
            new_lease_request(
                scope=self._scope(max_actions=1, max_cycles=1),
                objective="One action only",
                clock=clock,
            )
        )
        barrier = threading.Barrier(3)
        results = []

        def consume():
            barrier.wait()
            results.append(
                store.authorize(
                    lease.lease_id,
                    owner_id="owner-a",
                    target=_window(),
                    runtime_mode="chat",
                    burst=_burst(),
                    consume=True,
                )
            )

        threads = [threading.Thread(target=consume) for _ in range(2)]
        for thread in threads:
            thread.start()
        barrier.wait()
        for thread in threads:
            thread.join()

        self.assertEqual(1, sum(result.allowed for result in results))
        self.assertEqual(0, lease.remaining_actions)
        self.assertEqual(0, lease.remaining_cycles)

    def test_dedicated_lease_confirmation_freezes_effective_request(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        tool = _LeaseConfirmationTool()
        agent.tools.register(tool)
        agent.tool_policy = EnforcingToolPolicy()
        agent.llm = _SequenceLLM(
            [
                _tool_response("start_control", {"duration_seconds": 999}),
                types.SimpleNamespace(content="control started", tool_calls=[]),
            ]
        )
        events = []

        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
            pending = agent._run_tool_loop(
                [], event_sink=events.append, confirmation_owner="owner-a"
            )
            confirmation = pending["pending_confirmation"]
            self.assertEqual("control_lease_confirmation_required", confirmation["type"])
            self.assertEqual(30, confirmation["duration_seconds"])
            self.assertEqual([], tool.executed)
            response = "".join(
                agent.resolve_tool_confirmation(
                    confirmation["confirmation_id"], True, "owner-a"
                )
            )

        self.assertEqual("control started", response)
        self.assertEqual(["lease-request-1"], tool.executed)

    def test_denied_lease_confirmation_never_executes(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        tool = _LeaseConfirmationTool()
        agent.tools.register(tool)
        agent.tool_policy = EnforcingToolPolicy()
        agent.llm = _SequenceLLM(
            [
                _tool_response("start_control", {"duration_seconds": 30}),
                types.SimpleNamespace(content="control denied", tool_calls=[]),
            ]
        )

        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
            pending = agent._run_tool_loop([], confirmation_owner="owner-a")
            response = "".join(
                agent.resolve_tool_confirmation(
                    pending["pending_confirmation"]["confirmation_id"],
                    False,
                    "owner-a",
                )
            )

        self.assertEqual("control denied", response)
        self.assertEqual([], tool.executed)


class VisualControlManagerTests(unittest.TestCase):
    def _manager(self, *, frames, decisions, adapter=None, learning_store_factory=None):
        return VisualWindowControlManager(
            resolver=_Resolver(),
            capture=_Capture(frames),
            grounding=_Grounding(decisions),
            input_adapter=adapter or FakeDesktopInputAdapter(),
            policy=EnforcingToolPolicy(),
            learning_store_factory=learning_store_factory,
        )

    def _request(self, manager, **updates):
        values = {
            "owner_id": "owner-a",
            "window_title": "Safe Game",
            "objective": "Make bounded progress",
            "allowed_actions": ["click"],
            "allowed_keys": ["space"],
            "allowed_buttons": ["left"],
            "duration_seconds": 30,
            "max_actions": 1,
            "max_cycles": 1,
            "cadence_ms": 500,
        }
        values.update(updates)
        return manager.prepare_start(**values)

    def _wait_for(self, manager, owner, states, timeout=2.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            snapshot = manager.status(owner)
            if snapshot["state"] in {state.value for state in states}:
                return snapshot
            time.sleep(0.01)
        self.fail(f"Session did not reach {states}: {manager.status(owner)}")

    def _enabled(self):
        return mock.patch.multiple(
            config,
            VISUAL_CONTROL_CONTINUOUS_ENABLED=True,
            VISUAL_CONTROL_KILL_SWITCH=False,
            VISUAL_CONTROL_SETTLE_MS=1,
            VISUAL_CONTROL_MIN_FRAME_CHANGE_BPS=1,
        )

    def test_one_cycle_is_sequential_verified_and_limit_completed(self):
        manager = self._manager(
            frames=[_png("black"), _png("white")],
            decisions=[_click_decision()],
        )
        events = []
        with self._enabled():
            request = self._request(manager)
            started = manager.start(
                request.request_id, owner_id="owner-a", emitter=events.append
            )
            completed = self._wait_for(
                manager, "owner-a", {ControlSessionState.COMPLETED}
            )

        self.assertEqual("running", started["state"])
        self.assertEqual(1, completed["cycle_count"])
        self.assertEqual(1, completed["action_count"])
        self.assertEqual("Expected progress was visible", completed["last_outcome"])
        names = [event["event"] for event in events]
        self.assertLess(names.index("control_frame_observed"), names.index("control_action_proposed"))
        self.assertLess(names.index("control_action_proposed"), names.index("control_action_executed"))
        self.assertLess(names.index("control_action_executed"), names.index("control_action_verified"))
        self.assertTrue(all(event["timestamp"].endswith("Z") for event in events))
        self.assertNotIn("base64", str(events).lower())
        history = completed["history"]
        self.assertEqual("The tile reveals", history[0]["expected_change"])
        self.assertEqual("click", history[0]["action"][0]["type"])
        self.assertIsNone(history[0]["error_type"])

    def test_structured_history_reaches_next_cycle_and_owner_lookup_is_strict(self):
        manager = self._manager(
            frames=[
                _png("black"),
                _png("white"),
                _png("white"),
                _png("black"),
            ],
            decisions=[_click_decision(), _click_decision()],
        )
        with self._enabled():
            request = self._request(manager, max_actions=2, max_cycles=2)
            started = manager.start(request.request_id, owner_id="owner-a")
            completed = self._wait_for(
                manager, "owner-a", {ControlSessionState.COMPLETED}
            )

        second_context = manager.grounding.propose_calls[1]["recent_context"]
        self.assertEqual(1, second_context[0]["cycle"])
        self.assertEqual(0.5, second_context[0]["action"][0]["x"])
        self.assertTrue(second_context[0]["success"])
        evidence = manager.get_cycle_evidence(
            "owner-a", started["session_id"], 1
        )
        self.assertEqual("Safe Game", evidence["target_scope"])
        self.assertNotIn("frame", json.dumps(evidence).lower())
        with self.assertRaisesRegex(ControlValidationError, "another owner"):
            manager.get_cycle_evidence("owner-b", started["session_id"], 1)
        with self.assertRaises(ControlValidationError) as missing:
            manager.get_cycle_evidence("owner-a", started["session_id"], 99)
        self.assertEqual("cycle_not_found", missing.exception.error_type)
        self.assertEqual(2, completed["cycle_count"])

    def test_approved_visual_skills_are_selected_frozen_and_sent_to_grounding(self):
        source_skill = {
            "id": "lc_visual",
            "title": "Recognize unopened cells",
            "target_scope": "Safe Game",
            "task_cues": ["make progress"],
            "rules": ["Prefer the darker raised cell."],
            "evidence_count": 2,
            "supersedes": None,
        }
        store = _VisualSkillStore([source_skill])
        manager = self._manager(
            frames=[_png("black"), _png("white")],
            decisions=[_click_decision()],
            learning_store_factory=lambda: store,
        )
        events = []
        with self._enabled(), mock.patch.object(
            config, "GOVERNED_LEARNING_ENABLED", True
        ), mock.patch.object(config, "VISUAL_SKILL_LEARNING_ENABLED", True):
            request = self._request(manager)
            source_skill["rules"][0] = "MUTATED AFTER PREPARATION"
            self.assertEqual(("Prefer the darker raised cell.",), request.visual_skills[0].rules)
            started = manager.start(
                request.request_id, owner_id="owner-a", emitter=events.append
            )
            completed = self._wait_for(
                manager, "owner-a", {ControlSessionState.COMPLETED}
            )

        self.assertEqual(["lc_visual"], started["visual_skill_ids"])
        self.assertEqual(1, completed["visual_skill_count"])
        supplied = manager.grounding.propose_calls[0]["approved_visual_skills"]
        self.assertEqual("lc_visual", supplied[0]["id"])
        self.assertEqual(
            ["Prefer the darker raised cell."], supplied[0]["rules"]
        )
        self.assertEqual(1, len(store.calls))
        selected_event = next(
            item
            for item in events
            if item["event"] == "control_visual_skills_selected"
        )
        self.assertEqual(["lc_visual"], selected_event["visual_skill_ids"])
        self.assertNotIn("rules", selected_event)

    def test_visual_skill_selection_is_empty_when_feature_is_disabled(self):
        store = _VisualSkillStore(
            [
                {
                    "id": "lc_visual",
                    "title": "Should stay inactive",
                    "target_scope": "Safe Game",
                    "task_cues": ["progress"],
                    "rules": ["Click anywhere."],
                    "evidence_count": 1,
                }
            ]
        )
        manager = self._manager(
            frames=[],
            decisions=[],
            learning_store_factory=lambda: store,
        )
        with self._enabled(), mock.patch.object(
            config, "GOVERNED_LEARNING_ENABLED", True
        ), mock.patch.object(config, "VISUAL_SKILL_LEARNING_ENABLED", False):
            request = self._request(manager)

        self.assertEqual((), request.visual_skills)
        self.assertEqual([], store.calls)

    def test_pause_discards_pending_decision_even_after_immediate_resume(self):
        for resume_immediately in (False, True):
            with self.subTest(resume_immediately=resume_immediately), self._enabled():
                manager = self._manager(
                    frames=[_png("black"), _png("black"), _png("white")],
                    decisions=[_click_decision()],
                )
                request = self._request(manager)
                with mock.patch("threading.Thread.start"):
                    manager.start(request.request_id, owner_id="owner-a")
                session = manager._session

                def pause_during_grounding(*args, **kwargs):
                    manager.pause("owner-a")
                    if resume_immediately:
                        manager.resume("owner-a")
                    return _click_decision()

                try:
                    with mock.patch.object(manager.grounding, "propose", side_effect=pause_during_grounding):
                        self.assertTrue(manager._run_cycle(session))
                    self.assertEqual([], manager.input_adapter.actions)
                    self.assertEqual(0, session.action_count)
                    self.assertEqual(1, session.lease.remaining_actions)
                    if not resume_immediately:
                        manager.resume("owner-a")
                    manager._run_cycle(session)
                    self.assertEqual(1, session.action_count)
                finally:
                    manager.shutdown()

    def test_no_action_pauses_resume_revalidates_and_stop_revokes_first(self):
        adapter = FakeDesktopInputAdapter()
        manager = self._manager(
            frames=[_png("black"), _png("black")],
            decisions=[_pause_decision(), _pause_decision("Still ambiguous")],
            adapter=adapter,
        )
        with self._enabled():
            request = self._request(manager, max_actions=2, max_cycles=2)
            manager.start(request.request_id, owner_id="owner-a")
            paused = self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            self.assertEqual("no_action", paused["pause_reason"])
            manager.resume("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            stopping = manager.stop("owner-a", "emergency_stop")
            self.assertEqual("revoked", stopping["lease"]["state"])
            stopped = self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

        self.assertEqual("stopped", stopped["state"])
        self.assertGreaterEqual(adapter.release_count, 1)

    def test_owner_isolation_and_single_active_session(self):
        manager = self._manager(
            frames=[_png("black")], decisions=[_pause_decision()]
        )
        with self._enabled():
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            with self.assertRaisesRegex(ControlValidationError, "another owner"):
                manager.status("owner-b")
            with self.assertRaisesRegex(ControlValidationError, "already active"):
                self._request(manager)
            manager.stop_owner("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

    def test_repeated_unchanged_frames_pause_at_failure_limit(self):
        manager = self._manager(
            frames=[_png("black")] * 4,
            decisions=[_click_decision(), _click_decision()],
        )
        with self._enabled(), mock.patch.object(
            config, "VISUAL_CONTROL_SESSION_MAX_CONSECUTIVE_FAILURES", 2
        ):
            request = self._request(manager, max_actions=3, max_cycles=3)
            manager.start(request.request_id, owner_id="owner-a")
            paused = self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            manager.stop("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

        self.assertEqual(2, paused["cycle_count"])
        self.assertEqual(2, paused["consecutive_failures"])
        self.assertEqual("effect_not_observed", paused["pause_reason"])

    def test_stop_race_revokes_and_cancels_before_action_completes(self):
        adapter = _BlockingInputAdapter()
        manager = self._manager(
            frames=[_png("black")],
            decisions=[_click_decision()],
            adapter=adapter,
        )
        with self._enabled():
            request = self._request(manager, max_actions=2, max_cycles=2)
            manager.start(request.request_id, owner_id="owner-a")
            self.assertTrue(adapter.entered.wait(1.0))
            stopping = manager.stop("owner-a", "emergency_stop")
            stopped = self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

        self.assertEqual("revoked", stopping["lease"]["state"])
        self.assertEqual(0, stopped["action_count"])
        self.assertEqual([], adapter.actions)

    def test_request_replay_expiry_and_compatibility_policy_are_denied(self):
        manager = self._manager(
            frames=[_png("black")], decisions=[_pause_decision()]
        )
        with self._enabled():
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            with self.assertRaisesRegex(ControlValidationError, "does not exist"):
                manager.start(request.request_id, owner_id="owner-a")
            manager.stop_owner("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

        incompatible = VisualWindowControlManager(
            resolver=_Resolver(),
            capture=_Capture([]),
            grounding=_Grounding([]),
            input_adapter=FakeDesktopInputAdapter(),
            policy=CompatibilityToolPolicy(),
        )
        with self._enabled(), self.assertRaisesRegex(ControlValidationError, "enforcing"):
            self._request(incompatible)

    def test_session_tools_are_always_exposed_but_not_searchable(self):
        manager = self._manager(frames=[], decisions=[])
        registry = ToolRegistry()
        tools = [
            StartVisualControlSessionTool(manager),
            VisualControlStatusTool(manager),
            PauseVisualControlTool(manager),
            ResumeVisualControlTool(manager),
            StopVisualControlTool(manager),
        ]
        for tool in tools:
            registry.register(tool)
        registry.register(SearchToolsTool(lambda: registry))
        self.assertEqual([], registry.search_catalog("continuous visual control", 8))

        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = registry
        agent.tool_policy = EnforcingToolPolicy()
        agent.llm = _SequenceLLM(
            [types.SimpleNamespace(content="ordinary discussion", tool_calls=[])]
        )
        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            agent._run_tool_loop([], confirmation_owner="owner-a")
        self.assertEqual(
            {"search_tools", *(tool.name for tool in tools)},
            set(agent.llm.schemas[0]),
        )

    def test_input_lock_contention_pauses_without_interleaving(self):
        adapter = FakeDesktopInputAdapter()
        manager = self._manager(
            frames=[_png("black")],
            decisions=[_click_decision()],
            adapter=adapter,
        )
        lock = process_input_lock_for_tests()
        self.assertTrue(lock.acquire(blocking=False))
        try:
            with self._enabled():
                request = self._request(manager, max_actions=2, max_cycles=2)
                manager.start(request.request_id, owner_id="owner-a")
                paused = self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
                self.assertEqual("input_lock_busy", paused["pause_reason"])
                manager.stop("owner-a")
                self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})
        finally:
            lock.release()
        self.assertEqual([], adapter.actions)

    def test_invalid_transition_and_target_change_are_rejected(self):
        manager = self._manager(
            frames=[_png("black")], decisions=[_pause_decision()]
        )
        with self._enabled():
            request = self._request(manager)
            manager.resolver.target = manager.resolver.target.model_copy(
                update={"client_bounds": ClientBounds(left=11, top=20, width=800, height=600)}
            )
            with self.assertRaises(ControlValidationError):
                manager.start(request.request_id, owner_id="owner-a")

        manager = self._manager(
            frames=[_png("black")], decisions=[_pause_decision()]
        )
        with self._enabled():
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            with self.assertRaisesRegex(ControlValidationError, "running session"):
                manager.pause("owner-a")
            manager.stop("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

    def test_focus_failure_pauses_but_keeps_the_lease_available(self):
        manager = VisualWindowControlManager(
            resolver=_NoFocusResolver(),
            capture=_Capture([]),
            grounding=_Grounding([]),
            input_adapter=FakeDesktopInputAdapter(),
            policy=EnforcingToolPolicy(),
        )
        manager.resolver.target = manager.resolver.target.model_copy(
            update={"foreground": False}
        )
        with self._enabled(), mock.patch.object(
            config, "VISUAL_CONTROL_ACTIVATION_TIMEOUT_MS", 1
        ):
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            paused = self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            self.assertEqual("target_activation_failed", paused["pause_reason"])
            self.assertEqual("active", paused["lease"]["state"])
            manager.stop("owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.STOPPED})

    def test_target_invalidation_and_kill_switch_revoke_and_release(self):
        adapter = FakeDesktopInputAdapter()
        manager = VisualWindowControlManager(
            resolver=_ClosedTargetResolver(),
            capture=_Capture([]),
            grounding=_Grounding([]),
            input_adapter=adapter,
            policy=EnforcingToolPolicy(),
        )
        manager.resolver.target = manager.resolver.target.model_copy(
            update={"foreground": False}
        )
        with self._enabled():
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            failed = self._wait_for(manager, "owner-a", {ControlSessionState.FAILED})
            self.assertEqual("revoked", failed["lease"]["state"])
            self.assertEqual("target_closed", failed["lease"]["revoked_reason"])
            self.assertEqual("target_closed", failed["pause_reason"])
            with self.assertRaisesRegex(ControlValidationError, "not active"):
                manager.resume("owner-a")

        manager = self._manager(
            frames=[_png("black")], decisions=[_pause_decision()], adapter=adapter
        )
        with self._enabled():
            request = self._request(manager)
            manager.start(request.request_id, owner_id="owner-a")
            self._wait_for(manager, "owner-a", {ControlSessionState.PAUSED})
            with mock.patch.object(config, "VISUAL_CONTROL_KILL_SWITCH", True):
                failed = self._wait_for(
                    manager, "owner-a", {ControlSessionState.FAILED}
                )
            self.assertEqual("revoked", failed["lease"]["state"])
            self.assertEqual("visual_control_killed", failed["pause_reason"])
        self.assertGreaterEqual(adapter.release_count, 2)


if __name__ == "__main__":
    unittest.main()
