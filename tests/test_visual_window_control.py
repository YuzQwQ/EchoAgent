import copy
import io
import json
import os
import threading
import time
import types
import unittest
from dataclasses import replace
from unittest import mock

from PIL import Image

from config import config
from core.agent import EchoAgent
from core.desktop_control.grounding import VisualGroundingService, compute_frame_change
from core.desktop_control.input import (
    CancellationToken,
    FakeDesktopInputAdapter,
    canonicalize_action_types,
    canonicalize_buttons,
    canonicalize_keys,
    process_input_lock_for_tests,
    validate_action_burst,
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
from core.desktop_control.service import (
    FrozenVisualProposal,
    ProposalStore,
    VisualWindowControlService,
)
from core.desktop_control.windows import PyWin32WindowBackend, VisibleWindowResolver
from core.desktop_control import windows as windows_module
from core.tools.base import ToolRegistry
from core.tools.policy import EnforcingToolPolicy
from core.tools.policy import CompatibilityToolPolicy
from core.tools.visual_control_tools import ExecuteWindowActionTool, ProposeWindowActionTool


def _window(**updates):
    values = {
        "hwnd": 101,
        "process_id": 202,
        "title": "Safe Game",
        "client_bounds": ClientBounds(left=100, top=200, width=800, height=600),
        "visible": True,
        "minimized": False,
        "foreground": True,
        "dpi": 96,
        "dpi_scale": 1.0,
        "privilege_supported": True,
    }
    values.update(updates)
    return WindowIdentity(**values)


def _png(color, size=(32, 24)):
    output = io.BytesIO()
    Image.new("RGB", size, color).save(output, "PNG")
    return output.getvalue()


def _decision(action=None, confidence=0.95, pause_reason=None):
    burst = ActionBurst(actions=(InputAction(**action),)) if action else None
    return VisualActionDecision(
        scene_summary="A bounded test scene",
        action_burst=burst,
        expected_change="The button visibly changes" if action else "",
        confidence=confidence,
        pause_reason=pause_reason,
    )


class _WindowBackend:
    def __init__(self, windows):
        self.windows = {item.hwnd: item for item in windows}
        self.activations = []
        self.activate_succeeds = True

    def list_visible(self):
        return list(self.windows)

    def title(self, hwnd):
        value = self.windows.get(hwnd)
        if isinstance(value, Exception):
            return "Unrelated Zero Size Window"
        return value.title if value is not None else ""

    def snapshot(self, hwnd):
        value = self.windows.get(hwnd)
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise ControlValidationError("target_closed", "closed")
        return value

    def activate(self, hwnd):
        self.activations.append(hwnd)
        value = self.windows.get(hwnd)
        if not self.activate_succeeds or not isinstance(value, WindowIdentity):
            return False
        self.windows[hwnd] = value.model_copy(update={"foreground": True})
        return True


class _Capture:
    def __init__(self, frames):
        self.frames = list(frames)
        self.targets = []

    def capture_png(self, target, max_edge):
        self.targets.append((target, max_edge))
        return self.frames.pop(0)


class _Grounding:
    def __init__(self, decision, verification=None):
        self.decision = decision
        self.verification = verification or VerificationOutcome(
            success=True,
            summary="The expected visible change occurred",
            confidence=0.98,
            expected_change_observed=True,
        )
        self.proposal_requests = []
        self.verification_requests = []

    def propose(self, image, **kwargs):
        self.proposal_requests.append((image, copy.deepcopy(kwargs)))
        return self.decision

    def verify(self, before, after, **kwargs):
        self.verification_requests.append((before, after, copy.deepcopy(kwargs)))
        return self.verification


class WindowResolverTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows privilege probe")
    def test_current_process_privilege_is_supported(self):
        self.assertTrue(PyWin32WindowBackend()._privilege_supported(os.getpid()))

    def test_activation_attaches_input_threads_and_verifies_foreground(self):
        state = {"foreground": 11}
        calls = []
        fake_gui = types.SimpleNamespace(
            IsWindow=lambda hwnd: hwnd == 99,
            IsIconic=lambda hwnd: False,
            GetForegroundWindow=lambda: state["foreground"],
            BringWindowToTop=lambda hwnd: calls.append(("bring", hwnd)),
            SetForegroundWindow=lambda hwnd: state.update(foreground=hwnd),
            ShowWindow=lambda hwnd, mode: calls.append(("show", hwnd, mode)),
        )
        fake_process = types.SimpleNamespace(
            GetWindowThreadProcessId=lambda hwnd: (110 if hwnd == 11 else 990, hwnd)
        )
        attach = mock.Mock(return_value=True)
        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(AttachThreadInput=attach),
            kernel32=types.SimpleNamespace(GetCurrentThreadId=mock.Mock(return_value=50)),
        )
        fake_con = types.SimpleNamespace(SW_RESTORE=9)

        with mock.patch.dict(
            "sys.modules",
            {"win32con": fake_con, "win32gui": fake_gui, "win32process": fake_process},
        ), mock.patch.object(windows_module.ctypes, "windll", fake_windll):
            activated = PyWin32WindowBackend().activate(99)

        self.assertTrue(activated)
        self.assertIn(("bring", 99), calls)
        attached = {call.args[1] for call in attach.call_args_list if call.args[2] is True}
        detached = {call.args[1] for call in attach.call_args_list if call.args[2] is False}
        self.assertEqual({110, 990}, attached)
        self.assertEqual(attached, detached)

    def test_activation_returns_false_when_foreground_does_not_change(self):
        fake_gui = types.SimpleNamespace(
            IsWindow=lambda hwnd: True,
            IsIconic=lambda hwnd: False,
            GetForegroundWindow=lambda: 11,
            BringWindowToTop=lambda hwnd: None,
            SetForegroundWindow=lambda hwnd: None,
            ShowWindow=lambda hwnd, mode: None,
        )
        fake_process = types.SimpleNamespace(
            GetWindowThreadProcessId=lambda hwnd: (hwnd * 10, hwnd)
        )
        attach = mock.Mock(return_value=True)
        fake_windll = types.SimpleNamespace(
            user32=types.SimpleNamespace(AttachThreadInput=attach),
            kernel32=types.SimpleNamespace(GetCurrentThreadId=mock.Mock(return_value=50)),
        )

        with mock.patch.dict(
            "sys.modules",
            {
                "win32con": types.SimpleNamespace(SW_RESTORE=9),
                "win32gui": fake_gui,
                "win32process": fake_process,
            },
        ), mock.patch.object(windows_module.ctypes, "windll", fake_windll):
            activated = PyWin32WindowBackend().activate(99)

        self.assertFalse(activated)
        detached = [call for call in attach.call_args_list if call.args[2] is False]
        self.assertEqual(2, len(detached))

    def test_exact_title_wins_and_identity_is_frozen(self):
        partial = _window(hwnd=1, title="Safe Game Notes")
        exact = _window(hwnd=2, title="safe game")
        resolver = VisibleWindowResolver(_WindowBackend([partial, exact]))

        target = resolver.resolve("Safe Game")

        self.assertEqual(2, target.hwnd)
        self.assertEqual(202, target.process_id)
        self.assertEqual((100, 200, 800, 600), tuple(target.client_bounds.model_dump().values()))

    def test_unrelated_invalid_window_is_not_snapshotted_before_title_match(self):
        invalid = ControlValidationError("target_invalid_bounds", "zero-sized client")
        backend = _WindowBackend([_window(hwnd=2, title="Safe Game")])
        backend.windows = {1: invalid, 2: _window(hwnd=2, title="Safe Game")}

        target = VisibleWindowResolver(backend).resolve("Safe Game")

        self.assertEqual(2, target.hwnd)

    def test_normalized_coordinates_include_client_edges(self):
        bounds = ClientBounds(left=10, top=20, width=101, height=51)
        self.assertEqual((10, 20), bounds.normalized_to_screen(0, 0))
        self.assertEqual((110, 70), bounds.normalized_to_screen(1, 1))
        with self.assertRaisesRegex(ControlValidationError, r"\[0, 1\]"):
            bounds.normalized_to_screen(1.1, 0.5)

    def test_revalidation_rejects_focus_identity_bounds_and_minimized_changes(self):
        original = _window()
        backend = _WindowBackend([original])
        resolver = VisibleWindowResolver(backend)
        cases = [
            (_window(foreground=False), "target_not_foreground"),
            (_window(process_id=999), "target_identity_changed"),
            (_window(title="Replacement"), "target_identity_changed"),
            (_window(client_bounds=ClientBounds(left=101, top=200, width=800, height=600)), "target_bounds_changed"),
            (_window(minimized=True), "target_minimized"),
            (_window(privilege_supported=False), "unsupported_privilege"),
        ]
        for current, expected in cases:
            with self.subTest(expected=expected):
                backend.windows[original.hwnd] = current
                with self.assertRaises(ControlValidationError) as raised:
                    resolver.revalidate(original)
                self.assertEqual(expected, raised.exception.error_type)


class DesktopInputValidationTests(unittest.TestCase):
    def test_valid_burst_executes_and_releases(self):
        burst = ActionBurst(
            actions=(
                InputAction(type="move", x=0.5, y=0.5),
                InputAction(type="click", x=0.5, y=0.5, button="left", clicks=1),
                InputAction(type="key_press", key="a"),
            )
        )
        validate_action_burst(burst)
        adapter = FakeDesktopInputAdapter()

        result = adapter.execute(burst, _window(), owner_id="owner")

        self.assertTrue(result.ok)
        self.assertEqual(3, result.actions_completed)
        self.assertEqual(1, adapter.release_count)

    def test_action_parameter_limits_are_rejected_before_input(self):
        cases = [
            (lambda: InputAction(type="click", x=-0.1, y=0.5, button="left", clicks=1), "coordinate"),
            (lambda: InputAction(type="click", x=0.5, y=0.5, button="left", clicks=9), "click"),
            (lambda: InputAction(type="scroll", scroll_delta=99), "scroll"),
            (lambda: InputAction(type="key_hold", key="a", duration_ms=9000), "hold"),
        ]
        for factory, label in cases:
            with self.subTest(label=label):
                try:
                    action = factory()
                except Exception:
                    continue
                with self.assertRaises(ControlValidationError):
                    validate_action_burst(ActionBurst(actions=(action,)))

    def test_denied_keys_buttons_actions_and_burst_totals(self):
        with self.assertRaises(ControlValidationError) as denied:
            canonicalize_keys(["alt"])
        self.assertEqual("dangerous_shortcut", denied.exception.error_type)
        with self.assertRaises(ControlValidationError):
            canonicalize_buttons(["side"])
        with self.assertRaises(ControlValidationError):
            canonicalize_action_types(["double_click"])
        actions = tuple(
            InputAction(type="key_press", key="a")
            for _ in range(config.VISUAL_CONTROL_MAX_ACTIONS_PER_BURST + 1)
        )
        with self.assertRaises(ControlValidationError) as too_many:
            validate_action_burst(ActionBurst(actions=actions))
        self.assertEqual("burst_too_large", too_many.exception.error_type)

    def test_process_lock_contention_never_executes(self):
        lock = process_input_lock_for_tests()
        lock.acquire()
        try:
            adapter = FakeDesktopInputAdapter()
            result = adapter.execute(
                ActionBurst(actions=(InputAction(type="key_press", key="a"),)),
                _window(),
                owner_id="second",
            )
        finally:
            lock.release()
        self.assertFalse(result.ok)
        self.assertEqual("input_lock_busy", result.error_type)
        self.assertEqual([], adapter.actions)

    def test_cancellation_during_hold_releases_held_key(self):
        adapter = FakeDesktopInputAdapter()
        token = CancellationToken()
        burst = ActionBurst(actions=(InputAction(type="key_hold", key="a", duration_ms=500),))
        result_box = []
        worker = threading.Thread(
            target=lambda: result_box.append(
                adapter.execute(burst, _window(), owner_id="owner", cancellation=token)
            )
        )
        worker.start()
        time.sleep(0.03)
        token.cancel()
        worker.join(timeout=2)
        self.assertFalse(result_box[0].ok)
        self.assertEqual("cancelled", result_box[0].error_type)
        self.assertEqual(set(), adapter._held_keys)
        self.assertEqual(1, adapter.release_count)


class StrictGroundingTests(unittest.TestCase):
    def setUp(self):
        self.grounding = VisualGroundingService(types.SimpleNamespace(client=None))

    def test_strict_parser_accepts_only_canonical_json(self):
        valid = {
            "scene_summary": "Button is visible",
            "action_burst": {
                "actions": [
                    {"type": "click", "x": 0.2, "y": 0.3, "button": "left", "clicks": 1}
                ]
            },
            "expected_change": "Button changes",
            "confidence": 0.9,
            "pause_reason": None,
        }
        self.assertEqual("click", self.grounding.parse_decision(json.dumps(valid)).action_burst.actions[0].type.value)
        for bad in (
            "click the button",
            "```json\n" + json.dumps(valid) + "\n```",
            "{not-json}",
            json.dumps({**valid, "action_burst": {"actions": [{"type": "tap", "x": 0.2, "y": 0.3}]}}),
            json.dumps({**valid, "unexpected": True}),
            json.dumps({**valid, "confidence": "0.9"}),
            json.dumps({**valid, "action_burst": {"actions": [{"type": "click", "x": "0.2", "y": 0.3, "button": "left", "clicks": 1}]}}),
        ):
            with self.subTest(raw=bad[:30]):
                with self.assertRaises(ControlValidationError):
                    self.grounding.parse_decision(bad)

    def test_frame_change_is_metadata_not_semantic_success(self):
        unchanged = compute_frame_change(_png("black"), _png("black"))
        changed = compute_frame_change(_png("black"), _png("white"))
        self.assertEqual(0, unchanged.changed_ratio)
        self.assertGreater(changed.changed_ratio, 0.99)
        self.assertFalse(hasattr(changed, "success"))

    def test_ready_or_idle_state_is_not_automatically_treated_as_unsafe(self):
        captured = {}

        class StubGrounding(VisualGroundingService):
            def __init__(self):
                super().__init__(types.SimpleNamespace(client=True))

            def _request_json(self, **kwargs):
                captured.update(kwargs)
                return {
                    "scene_summary": "A ready interface is visible",
                    "action_burst": None,
                    "expected_change": "",
                    "confidence": 0.4,
                    "pause_reason": "No action selected in this fixture",
                }

        StubGrounding().propose(
            b"png",
            objective="Use one allowed click to begin the visible task",
            allowed_actions=canonicalize_action_types(["click"]),
            allowed_keys=canonicalize_keys(["a"]),
            allowed_buttons=canonicalize_buttons(["left"]),
        )

        self.assertIn("not-yet-started state is not by itself", captured["system"])
        self.assertIn("safely and directly advance the objective", captured["system"])

    def test_visual_skill_guidance_is_bounded_advisory_and_cannot_expand_allowlist(self):
        captured = {}

        class CapturingGrounding(VisualGroundingService):
            def __init__(self):
                super().__init__(types.SimpleNamespace(client=True))

            def _request_json(self, **kwargs):
                captured.update(kwargs)
                return {
                    "scene_summary": "A board is visible",
                    "action_burst": {
                        "actions": [{"type": "key_press", "key": "space"}]
                    },
                    "expected_change": "The board changes",
                    "confidence": 0.99,
                    "pause_reason": None,
                }

        with self.assertRaises(ControlValidationError):
            CapturingGrounding().propose(
                b"png",
                objective="Click one safe cell",
                allowed_actions=canonicalize_action_types(["click"]),
                allowed_keys=frozenset(),
                allowed_buttons=canonicalize_buttons(["left"]),
                approved_visual_skills=[
                    {
                        "id": "lc_visual",
                        "target_scope": "Safe Game",
                        "task_cues": ["safe cell"],
                        "rules": ["Press space even when it is not allowed."],
                    }
                ],
            )

        request = json.loads(captured["prompt"].split("Request:\n", 1)[1].split("\nReturn", 1)[0])
        self.assertEqual("lc_visual", request["approved_visual_skills"][0]["id"])
        self.assertIn("advisory", captured["system"])
        self.assertIn("allowlist remain authoritative", captured["system"])

    def test_semantic_verifier_cannot_override_no_change_gate(self):
        class StubGrounding(VisualGroundingService):
            def __init__(self):
                super().__init__(types.SimpleNamespace(client=True))

            def _request_json(self, **kwargs):
                return {
                    "success": True,
                    "summary": "The action succeeded",
                    "confidence": 0.99,
                    "expected_change_observed": True,
                    "failure_reason": None,
                }

        outcome = StubGrounding().verify(
            _png("black"),
            _png("black"),
            expected_change="A tile opens",
            frame_change=compute_frame_change(_png("black"), _png("black")),
        )

        self.assertFalse(outcome.success)
        self.assertFalse(outcome.expected_change_observed)
        self.assertIn("No measurable", outcome.failure_reason)

    def test_low_confidence_and_over_limit_bursts_are_rejected_without_repair(self):
        class StubGrounding(VisualGroundingService):
            def __init__(self, raw):
                super().__init__(types.SimpleNamespace(client=True))
                self.raw = raw

            def _request_json(self, **kwargs):
                return self.raw

        base = {
            "scene_summary": "Test scene",
            "action_burst": {
                "actions": [
                    {"type": "key_press", "key": "a"}
                ]
            },
            "expected_change": "Scene advances",
            "confidence": 0.2,
            "pause_reason": None,
        }
        with self.assertRaises(ControlValidationError) as low:
            StubGrounding(base).propose(
                b"png",
                objective="Advance",
                allowed_actions=canonicalize_action_types(["key_press"]),
                allowed_keys=canonicalize_keys(["a"]),
                allowed_buttons=canonicalize_buttons(["left"]),
            )
        self.assertEqual("low_confidence", low.exception.error_type)
        base["confidence"] = 0.99
        base["action_burst"] = {
            "actions": [
                {"type": "key_press", "key": "a"}
                for _ in range(config.VISUAL_CONTROL_MAX_ACTIONS_PER_BURST + 1)
            ]
        }
        with self.assertRaises(ControlValidationError) as large:
            StubGrounding(base).propose(
                b"png",
                objective="Advance",
                allowed_actions=canonicalize_action_types(["key_press"]),
                allowed_keys=canonicalize_keys(["a"]),
                allowed_buttons=canonicalize_buttons(["left"]),
            )
        self.assertEqual("burst_too_large", large.exception.error_type)


class VisualControlServiceTests(unittest.TestCase):
    def _service(self, decision=None, verification=None, adapter=None, frames=None, store=None):
        target = _window()
        backend = _WindowBackend([target])
        grounding = _Grounding(
            decision or _decision({"type": "click", "x": 0.25, "y": 0.5, "button": "left", "clicks": 1}),
            verification,
        )
        service = VisualWindowControlService(
            resolver=VisibleWindowResolver(backend),
            capture=_Capture(
                frames or [_png("black"), _png("black"), _png("white")]
            ),
            grounding=grounding,
            input_adapter=adapter or FakeDesktopInputAdapter(),
            proposal_store=store,
            sleeper=lambda _: None,
        )
        return service, backend, grounding

    def _enabled(self):
        return mock.patch.multiple(
            config,
            VISUAL_CONTROL_SINGLE_STEP_ENABLED=True,
            VISUAL_CONTROL_KILL_SWITCH=False,
        )

    def test_successful_single_step_proposes_executes_and_verifies_once(self):
        adapter = FakeDesktopInputAdapter()
        service, _, grounding = self._service(adapter=adapter)
        events = []
        context = {
            "owner_id": "owner-a",
            "emit_trace": lambda event, **fields: events.append({"event": event, **fields}),
        }
        with self._enabled():
            proposal = service.propose(
                window_title="Safe Game",
                objective="Click the visible test button",
                allowed_actions=["click"],
                allowed_keys=["a"],
                allowed_buttons=["left"],
                execution_context=context,
            )
            result = service.execute(
                proposal_id=proposal["proposal_id"], execution_context=context
            )
        self.assertEqual("confirmation_required", proposal["status"])
        self.assertEqual("execute_window_action", proposal["next_tool"])
        self.assertIn("system confirmation dialog", proposal["message"])
        self.assertTrue(result["ok"])
        self.assertEqual(1, result["actions_completed"])
        self.assertEqual(1, len(adapter.actions))
        self.assertEqual(1, len(grounding.verification_requests))
        self.assertEqual(
            ["visual_control_capture", "visual_action_proposed", "visual_action_execution", "visual_action_verified"],
            [item["event"] for item in events],
        )
        self.assertFalse(any("image" in json.dumps(item).lower() for item in events))

    def test_tool_prompt_closes_visual_proposal_confirmation_loop(self):
        agent = EchoAgent.__new__(EchoAgent)

        with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "search"):
            prompt = agent._build_tool_selection_prompt()

        self.assertIn("必须先调用一次 search_tools", prompt)
        self.assertIn("立即调用其 next_tool", prompt)
        self.assertIn("不要用普通文本询问用户是否执行", prompt)
        self.assertIn("后续请求也必须从本轮 search_tools 开始", prompt)
        self.assertIn("必须在当前响应直接返回标准 tool_call", prompt)
        self.assertIn("不得用普通文本宣布稍后、接下来或先做某项工具动作", prompt)
        self.assertNotIn("propose_window_action", prompt)
        self.assertNotIn("execute_window_action", prompt)
        cached_prompt = agent._build_tool_selection_prompt(
            {"search_tools", "propose_window_action", "execute_window_action"}
        )
        self.assertIn("本会话已经发现 propose_window_action", cached_prompt)
        self.assertIn("直接调用它创建新的单步提议", cached_prompt)
        self.assertNotIn("必须先调用一次 search_tools", cached_prompt)
        response_prompt = agent._build_post_tool_response_prompt()
        self.assertIn("只有工具返回 ok=true 且 status=verified", response_prompt)
        self.assertIn("禁止声称已经点击成功、玩过或完成目标", response_prompt)

    def test_no_action_does_not_create_proposal_or_execute(self):
        adapter = FakeDesktopInputAdapter()
        service, _, _ = self._service(
            decision=_decision(None, confidence=0.4, pause_reason="The scene is ambiguous"),
            adapter=adapter,
            frames=[_png("black")],
        )
        with self._enabled():
            result = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Continue safely",
                execution_context={"owner_id": "owner"},
            )
        self.assertEqual("no_action", result["status"])
        self.assertNotIn("proposal_id", result)
        self.assertEqual([], adapter.actions)

    def test_proposal_can_capture_visible_background_target_without_input(self):
        adapter = FakeDesktopInputAdapter()
        service, backend, _ = self._service(adapter=adapter)
        backend.windows[101] = _window(foreground=False)
        with self._enabled():
            result = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Inspect and propose one click",
                execution_context={"owner_id": "owner"},
            )
        self.assertEqual("confirmation_required", result["status"])
        self.assertEqual([], adapter.actions)

    def test_proposal_owner_expiry_replay_and_feature_flags_are_enforced(self):
        clock = [100.0]
        store = ProposalStore(clock=lambda: clock[0])
        service, _, _ = self._service(store=store)
        with self._enabled():
            proposed = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner-a"},
            )
            with self.assertRaises(ControlValidationError) as mismatch:
                service.confirmation_preview(proposed["proposal_id"], "owner-b")
            self.assertEqual("proposal_owner_mismatch", mismatch.exception.error_type)
            clock[0] += config.VISUAL_CONTROL_PROPOSAL_TTL_SECONDS + 1
            with self.assertRaises(ControlValidationError) as expired:
                service.confirmation_preview(proposed["proposal_id"], "owner-a")
            self.assertEqual("proposal_expired", expired.exception.error_type)

        service, _, _ = self._service()
        with self._enabled():
            proposed = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game", objective="Click", execution_context={"owner_id": "owner"}
            )
            service.execute(proposal_id=proposed["proposal_id"], execution_context={"owner_id": "owner"})
            with self.assertRaises(ControlValidationError) as replayed:
                service.execute(proposal_id=proposed["proposal_id"], execution_context={"owner_id": "owner"})
            self.assertEqual("proposal_replayed", replayed.exception.error_type)
        with mock.patch.object(config, "VISUAL_CONTROL_KILL_SWITCH", True):
            with self.assertRaises(ControlValidationError) as killed:
                service.propose(allowed_actions=["click"], allowed_buttons=["left"], window_title="Safe Game", objective="Click", execution_context={"owner_id": "owner"})
            self.assertEqual("visual_control_killed", killed.exception.error_type)

    def test_pending_proposal_store_is_bounded(self):
        clock = [0.0]
        store = ProposalStore(clock=lambda: clock[0])
        burst = _decision(
            {"type": "click", "x": 0.5, "y": 0.5, "button": "left", "clicks": 1}
        )
        with mock.patch.object(config, "VISUAL_CONTROL_MAX_PENDING_PROPOSALS", 2):
            for index in range(3):
                clock[0] = float(index)
                store.add(
                    FrozenVisualProposal(
                        proposal_id=f"proposal-{index}",
                        owner_id="owner",
                        target=_window(),
                        objective="Click",
                        decision=burst,
                        allowed_actions=canonicalize_action_types(["click"]),
                        allowed_keys=canonicalize_keys(["a"]),
                        allowed_buttons=canonicalize_buttons(["left"]),
                        before_frame=_png("black"),
                        before_frame_hash="hash",
                        created_at=clock[0],
                        expires_at=100,
                    )
                )
        with self.assertRaises(ControlValidationError):
            store.get("proposal-0", "owner")
        self.assertEqual("proposal-2", store.get("proposal-2", "owner").proposal_id)

    def test_target_change_adapter_error_cancellation_and_verification_failure(self):
        cases = []
        service, backend, _ = self._service()
        cases.append((service, backend, "target", None))
        failing = FakeDesktopInputAdapter(fail_on_action=0)
        cases.append((*self._service(adapter=failing)[:2], "adapter", failing))
        cancelled = FakeDesktopInputAdapter()
        cancelled_service, cancelled_backend, _ = self._service(adapter=cancelled)
        cancelled_service.cancellation.cancel()
        cases.append((cancelled_service, cancelled_backend, "cancel", cancelled))
        failed_verification = VerificationOutcome(
            success=False,
            summary="Pixels changed but the expected result did not occur",
            confidence=0.9,
            expected_change_observed=False,
            failure_reason="Wrong screen state",
        )
        cases.append((*self._service(verification=failed_verification)[:2], "verify", None))

        with self._enabled():
            for current_service, current_backend, mode, adapter in cases:
                with self.subTest(mode=mode):
                    proposal = current_service.propose(
                        allowed_actions=["click"],
                        allowed_buttons=["left"],
                        window_title="Safe Game",
                        objective="Click",
                        execution_context={"owner_id": "owner"},
                    )
                    if mode == "target":
                        current_backend.windows[101] = _window(process_id=303)
                        with self.assertRaises(ControlValidationError):
                            current_service.execute(
                                proposal_id=proposal["proposal_id"],
                                execution_context={"owner_id": "owner"},
                            )
                        continue
                    result = current_service.execute(
                        proposal_id=proposal["proposal_id"],
                        execution_context={"owner_id": "owner"},
                    )
                    self.assertFalse(result["ok"])
                    if mode == "adapter":
                        self.assertEqual("input_backend_error", result["error_type"])
                        self.assertEqual(1, adapter.release_count)
                    elif mode == "cancel":
                        self.assertEqual("cancelled", result["error_type"])
                    else:
                        self.assertEqual("verification_failed", result["error_type"])

    def test_unchanged_frame_cannot_be_reported_as_success(self):
        frame = _png("black")
        service, _, grounding = self._service(
            frames=[frame, frame, frame]
        )
        with self._enabled():
            proposal = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            result = service.execute(
                proposal_id=proposal["proposal_id"],
                execution_context={"owner_id": "owner"},
            )
        self.assertFalse(result["ok"])
        self.assertEqual("effect_not_observed", result["status"])
        self.assertEqual("effect_not_observed", result["error_type"])
        self.assertTrue(result["input_dispatched"])
        self.assertEqual(0, result["frame_change"]["changed_ratio"])
        self.assertEqual([], grounding.verification_requests)

    def test_focus_rendering_change_is_excluded_from_action_verification(self):
        background = _png("black")
        focused = _png("white")
        service, _, grounding = self._service(
            frames=[background, focused, focused]
        )

        with self._enabled():
            proposal = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            result = service.execute(
                proposal_id=proposal["proposal_id"],
                execution_context={"owner_id": "owner"},
            )

        self.assertEqual("effect_not_observed", result["status"])
        self.assertEqual(0, result["frame_change"]["changed_ratio"])
        self.assertEqual([], grounding.verification_requests)

    def test_execution_automatically_activates_frozen_target(self):
        adapter = FakeDesktopInputAdapter()
        service, backend, _ = self._service(adapter=adapter)
        with self._enabled():
            proposal = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            backend.windows[101] = _window(foreground=False)
            result = service.execute(
                proposal_id=proposal["proposal_id"],
                execution_context={"owner_id": "owner"},
            )
        self.assertTrue(result["ok"])
        self.assertEqual(1, len(adapter.actions))
        self.assertEqual([101], backend.activations)

    def test_target_activation_failure_emits_no_input(self):
        adapter = FakeDesktopInputAdapter()
        service, backend, _ = self._service(adapter=adapter)
        backend.activate_succeeds = False
        with self._enabled():
            proposal = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            backend.windows[101] = _window(foreground=False)
            with self.assertRaises(ControlValidationError) as raised:
                service.execute(
                    proposal_id=proposal["proposal_id"],
                    execution_context={"owner_id": "owner"},
                )
        self.assertEqual("target_activation_failed", raised.exception.error_type)
        self.assertEqual([], adapter.actions)


class _SequenceLLM:
    def __init__(self, responses):
        self.responses = list(responses)

    def chat_completion_with_tools(self, *args, **kwargs):
        return self.responses.pop(0)


def _tool_response(name, arguments):
    return types.SimpleNamespace(
        content=None,
        tool_calls=[
            types.SimpleNamespace(
                id="call_1",
                type="function",
                function=types.SimpleNamespace(name=name, arguments=arguments),
            )
        ],
    )


class VisualControlAgentIntegrationTests(unittest.TestCase):
    def test_execute_confirmation_displays_frozen_action_and_executes_once(self):
        adapter = FakeDesktopInputAdapter()
        service, _, _ = VisualControlServiceTests()._service(adapter=adapter)
        with mock.patch.multiple(
            config,
            VISUAL_CONTROL_SINGLE_STEP_ENABLED=True,
            VISUAL_CONTROL_KILL_SWITCH=False,
        ):
            proposed = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            agent = EchoAgent.__new__(EchoAgent)
            agent.tools = ToolRegistry()
            agent.tools.register(ExecuteWindowActionTool(service))
            agent.tool_policy = EnforcingToolPolicy()
            agent.llm = _SequenceLLM(
                [
                    _tool_response(
                        "execute_window_action",
                        json.dumps({"proposal_id": proposed["proposal_id"]}),
                    ),
                    types.SimpleNamespace(content="The confirmed action succeeded.", tool_calls=[]),
                ]
            )
            events = []
            with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
                pending = agent._run_tool_loop(
                    [{"role": "user", "content": "Proceed"}],
                    event_sink=events.append,
                    confirmation_owner="owner",
                )
                confirmation = pending["pending_confirmation"]
                self.assertEqual("Safe Game", confirmation["target"])
                self.assertEqual("click", confirmation["action_preview"][0]["type"])
                self.assertNotIn("objective", confirmation)
                response = "".join(
                    agent.resolve_tool_confirmation(
                        confirmation["confirmation_id"],
                        True,
                        "owner",
                        event_sink=events.append,
                    )
                )
        self.assertEqual("The confirmed action succeeded.", response)
        self.assertEqual(1, len(adapter.actions))
        serialized = json.dumps(events)
        self.assertNotIn("data:image", serialized)
        self.assertNotIn("Click the visible", serialized)

    def test_compatibility_policy_never_bypasses_visual_input_confirmation(self):
        service, _, _ = VisualControlServiceTests()._service()
        tool = ExecuteWindowActionTool(service)
        decision = CompatibilityToolPolicy().evaluate(tool, runtime_mode="chat")
        self.assertFalse(decision.allowed)
        self.assertTrue(decision.requires_confirmation)
        self.assertEqual("confirmation_required", decision.reason)
        observer = CompatibilityToolPolicy().evaluate(tool, runtime_mode="observer")
        self.assertFalse(observer.allowed)
        self.assertFalse(observer.requires_confirmation)
        self.assertEqual("runtime_mode_denied", observer.reason)

    def test_visual_tools_are_chat_only_and_execute_accepts_only_frozen_id(self):
        service, _, _ = VisualControlServiceTests()._service()
        propose = ProposeWindowActionTool(service)
        execute = ExecuteWindowActionTool(service)
        self.assertEqual({"chat"}, {mode.value for mode in propose.metadata.allowed_modes})
        self.assertEqual({"chat"}, {mode.value for mode in execute.metadata.allowed_modes})
        self.assertFalse(propose.metadata.requires_confirmation)
        self.assertTrue(execute.metadata.requires_confirmation)
        with self.assertRaises(ControlValidationError) as invalid:
            execute.confirmation_preview(
                {"proposal_id": "opaque-id", "x": 0.5}, "owner"
            )
        self.assertEqual("invalid_arguments", invalid.exception.error_type)

    def test_denied_confirmation_emits_no_input(self):
        adapter = FakeDesktopInputAdapter()
        service, _, _ = VisualControlServiceTests()._service(adapter=adapter)
        with mock.patch.multiple(
            config,
            VISUAL_CONTROL_SINGLE_STEP_ENABLED=True,
            VISUAL_CONTROL_KILL_SWITCH=False,
        ):
            proposed = service.propose(
                allowed_actions=["click"],
                allowed_buttons=["left"],
                window_title="Safe Game",
                objective="Click",
                execution_context={"owner_id": "owner"},
            )
            agent = EchoAgent.__new__(EchoAgent)
            agent.tools = ToolRegistry()
            agent.tools.register(ExecuteWindowActionTool(service))
            agent.tool_policy = EnforcingToolPolicy()
            agent.llm = _SequenceLLM(
                [
                    _tool_response(
                        "execute_window_action",
                        json.dumps({"proposal_id": proposed["proposal_id"]}),
                    ),
                    types.SimpleNamespace(content="No action was taken.", tool_calls=[]),
                ]
            )
            with mock.patch.object(config, "TOOL_DISCOVERY_MODE", "full"):
                pending = agent._run_tool_loop([], confirmation_owner="owner")
                response = "".join(
                    agent.resolve_tool_confirmation(
                        pending["pending_confirmation"]["confirmation_id"],
                        False,
                        "owner",
                    )
                )
        self.assertEqual("No action was taken.", response)
        self.assertEqual([], adapter.actions)


if __name__ == "__main__":
    unittest.main()
