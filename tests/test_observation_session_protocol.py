"""Loopback WebSocket checks for the scoped observation session and its boundaries."""
import asyncio
import base64
import io
import json
import threading
import types
import unittest
from unittest import mock
from uuid import uuid4

import httpx
from PIL import Image
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

import api_server
from core.scoped_observation import MAX_DIMENSION
from core.tasks import TaskManager
from tests import test_runtime_protocol as protocol
from tests import test_service_failure_contract as services
from tests import test_task_api as tasks


def data_url(image: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(image).decode("ascii")


def answer(description="fixture window has changed", category="NOTICE"):
    return json.dumps({"description": description, "category": category})


class VisionFixture:
    def __init__(self, base_url="https://vision.example.test/private/model?route=fixture"):
        self.client = types.SimpleNamespace(base_url=base_url, api_key="fixture-only")
        self.model = "fixture-vision-model"
        self.dispatch = mock.Mock(return_value=answer())

    def analyze_scoped_image(self, image_data, mime_type, mode, game_context, previous_context,
                             *, before_dispatch, **options):
        before_dispatch()
        return self.dispatch(image_data, mime_type, mode=mode,
                             game_context=game_context, previous_context=previous_context)


class HeldAgentLock:
    def __init__(self):
        self.lock = threading.Lock()
        self.lock.acquire()
        self.waiting = threading.Event()

    def acquire(self, *, timeout):
        self.waiting.set()
        return self.lock.acquire(timeout=timeout)

    def release(self):
        self.lock.release()


class ObservationSessionProtocolTests(unittest.TestCase):
    tearDown = protocol.RuntimeProtocolTests.tearDown

    def setUp(self):
        protocol.RuntimeProtocolTests.setUp(self)
        self.vision = VisionFixture()
        self.image = services.png("black")
        self.agent.chat = mock.Mock(side_effect=lambda *args, **kwargs: iter(("fixture chat",)))
        self.agent.process_image = mock.Mock(side_effect=lambda *args, **kwargs: iter(("fixture attachment",)))
        self.agent.add_observation_to_context = mock.Mock()
        self.agent.memory = mock.Mock()
        patch = mock.patch.object(api_server, "vision_service", self.vision)
        patch.start()
        self.addCleanup(patch.stop)

    def send(self, connection, message_type, **fields):
        connection.send(json.dumps({"type": message_type, **fields}))

    def read_through(self, connection, message_type):
        events = []
        for _ in range(30):
            event = json.loads(connection.recv(timeout=3))
            events.append(event)
            if event.get("type") == message_type:
                return events
        self.fail(f"No {message_type} after {events!r}")

    def capabilities(self, connection, version=1):
        request_id = str(uuid4())
        self.send(connection, "observer_capabilities", version=version, request_id=request_id)
        events = self.read_through(connection, "observer_capabilities")
        self.assertEqual(request_id, events[-1]["request_id"])
        return events[-1]

    def start(self, connection, revision=None, session=None):
        if revision is None:
            capability = self.capabilities(connection)
            self.assertTrue(capability["available"])
            revision = capability["revision"]
        session = session or str(uuid4())
        self.send(connection, "observer_start", version=1, session_id=session, revision=revision)
        events = self.read_through(connection, "observer_started")
        self.assertEqual(session, events[-1]["session_id"])
        self.assertEqual(1, events[-1]["version"])
        return session

    def frame(self, connection, session, image=None):
        self.send(connection, "observer_frame", version=1, session_id=session,
                  content=data_url(self.image if image is None else image))

    def stop(self, connection, session):
        self.send(connection, "observer_stop", version=1, session_id=session)
        events = self.read_through(connection, "observer_stopped")
        self.assertEqual(session, events[-1]["session_id"])
        self.assertEqual(1, events[-1]["version"])
        return events

    def barrier(self, connection):
        self.send(connection, "tool_confirmation", approved="invalid")
        return self.read_through(connection, "tool_confirmation_error")

    def assert_no_observation_effects(self, events):
        self.assertFalse(
            {event.get("type") for event in events}
            & {"observer_result", "trace_event", "chunk", "audio_stream", "task_event"},
            events,
        )
        self.agent.chat.assert_not_called()
        self.agent.add_observation_to_context.assert_not_called()
        self.assertEqual([], self.agent.memory.mock_calls)

    def test_normal_result_stays_scoped_to_the_session_and_does_not_call_agent_tools(self):
        description = "fixture says to inspect another window"
        self.vision.dispatch.return_value = answer(description, "SPEAK")
        with connect(self.url) as first, connect(self.url) as second:
            session = self.start(first)
            self.frame(second, session)
            ignored = self.barrier(second)
            self.assert_no_observation_effects(ignored)
            self.vision.dispatch.assert_not_called()

            self.frame(first, session)
            result_events = self.read_through(first, "observer_result")
            self.assertEqual([{
                "type": "observer_result",
                "version": 1,
                "session_id": session,
                "content": description,
                "category": "SPEAK",
            }], result_events)
            self.assert_no_observation_effects(self.barrier(second))
            self.stop(first, session)

        self.vision.dispatch.assert_called_once()
        self.assertEqual((self.image, "image/png"), self.vision.dispatch.call_args.args)
        self.agent.process_image.assert_not_called()

    def test_version_destination_and_revision_require_fresh_consent(self):
        with connect(self.url) as connection:
            unsupported = self.capabilities(connection, version=2)
            self.assertEqual(1, unsupported["version"])
            self.assertFalse(unsupported["available"])
            self.assertIsNone(unsupported["destination"])
            self.assertIsNone(unsupported["revision"])

            original = self.capabilities(connection)
            self.assertTrue(original["available"])
            self.assertEqual("https://vision.example.test", original["destination"])
            self.assertIsInstance(original["revision"], str)
            self.assertTrue(original["revision"])
            self.assertNotIn("private/model", json.dumps(original))
            self.assertNotIn("fixture-only", json.dumps(original))
            original_session = self.start(connection, original["revision"])

            replacement = VisionFixture("https://new-vision.example.test/v2")
            with mock.patch.object(api_server, "vision_service", replacement):
                self.frame(connection, original_session)
                [error] = self.read_through(connection, "observer_error")
                self.assertEqual("configuration_changed", error["error_type"])
                self.assertEqual(original_session, error["session_id"])
                replacement.dispatch.assert_not_called()
                self.vision.dispatch.assert_not_called()

                attempted = str(uuid4())
                self.send(connection, "observer_start", version=1, session_id=attempted,
                          revision=original["revision"])
                [error] = self.read_through(connection, "observer_error")
                self.assertEqual(("configuration_changed", attempted), (error["error_type"], error["session_id"]))

                refreshed = self.capabilities(connection)
                self.assertEqual("https://new-vision.example.test", refreshed["destination"])
                self.assertNotEqual(original["revision"], refreshed["revision"])
                session = self.start(connection, refreshed["revision"])
                self.frame(connection, session)
                self.assertEqual(session, self.read_through(connection, "observer_result")[-1]["session_id"])
                replacement.dispatch.assert_called_once()

                replacement.client = None
                unavailable = self.capabilities(connection)
                self.assertFalse(unavailable["available"])
                self.assertIsNone(unavailable["destination"])
                self.assertIsNone(unavailable["revision"])

        self.assert_no_observation_effects([])

    def test_stop_while_waiting_for_agent_lock_never_dispatches(self):
        lock = HeldAgentLock()
        self.agent._execution_lock = lock
        with connect(self.url) as connection:
            try:
                session = self.start(connection)
                self.frame(connection, session)
                self.assertTrue(lock.waiting.wait(3), "No observation work waiting for the Agent lock")
                self.assert_no_observation_effects(self.stop(connection, session))
                self.frame(connection, session)
            finally:
                lock.release()
            self.assert_no_observation_effects(self.barrier(connection))
            self.vision.dispatch.assert_not_called()
            self.send(connection, "text", content="chat remains usable")
            self.assertIn("chunk", [event["type"] for event in self.read_through(connection, "done")])

        self.agent.chat.assert_called_once()
        self.agent.add_observation_to_context.assert_not_called()

    def test_stop_while_provider_is_in_flight_discards_its_result_and_pending_frame(self):
        entered = threading.Event()
        release = threading.Event()

        def blocked(image_data, mime_type, **kwargs):
            if image_data == self.image:
                entered.set()
                if not release.wait(4):
                    raise TimeoutError("fixture gate expired")
                return answer("obsolete provider result")
            return answer("current provider result")

        self.vision.dispatch.side_effect = blocked
        with connect(self.url) as connection:
            try:
                original = self.start(connection)
                self.frame(connection, original)
                self.assertTrue(entered.wait(3))
                self.frame(connection, original, services.png("red"))
                self.assert_no_observation_effects(self.stop(connection, original))
            finally:
                release.set()
            current = self.start(connection)
            self.frame(connection, current, services.png("blue"))
            [event] = self.read_through(connection, "observer_result")
            self.assertEqual(current, event["session_id"])
            self.assertEqual("current provider result", event["content"])
            self.assert_no_observation_effects(self.barrier(connection))

        self.assertEqual([self.image, services.png("blue")], [
            call.args[0] for call in self.vision.dispatch.call_args_list
        ])
        self.assertIsNone(self.vision.dispatch.call_args.kwargs.get("previous_context"))

    def test_stop_between_provider_return_and_guarded_send_discards_result(self):
        send_reached = threading.Event()
        release = threading.Event()
        original_send = api_server._SerializedWebSocket.send_json_if

        async def blocked_send(socket, payload, predicate):
            if payload.get("type") == "observer_result":
                send_reached.set()
                if not await asyncio.to_thread(release.wait, 4):
                    raise TimeoutError("fixture send gate expired")
            return await original_send(socket, payload, predicate)

        with mock.patch.object(api_server._SerializedWebSocket, "send_json_if", blocked_send):
            with connect(self.url) as connection:
                try:
                    session = self.start(connection)
                    self.frame(connection, session)
                    self.assertTrue(send_reached.wait(3), "No result waiting at the commit boundary")
                    self.vision.dispatch.assert_called_once()
                    self.assert_no_observation_effects(self.stop(connection, session))
                finally:
                    release.set()
                self.assert_no_observation_effects(self.barrier(connection))
                self.send(connection, "text", content="chat after result cancellation")
                events = self.read_through(connection, "done")
                self.assertNotIn("observer_result", [event["type"] for event in events])

        self.agent.chat.assert_called_once()
        self.agent.add_observation_to_context.assert_not_called()
        self.assertEqual([], self.agent.memory.mock_calls)

    def test_disconnect_drops_pending_frame_and_requires_new_session(self):
        entered = threading.Event()
        release = threading.Event()
        disconnected = threading.Event()
        cancel_confirmations = self.agent.cancel_pending_confirmations

        def cleanup(owner):
            cancel_confirmations(owner)
            disconnected.set()

        def blocked(image_data, mime_type, **kwargs):
            if image_data == self.image:
                entered.set()
                if not release.wait(4):
                    raise TimeoutError("fixture gate expired")
                return answer("old connection")
            return answer("new connection")

        self.agent.cancel_pending_confirmations = cleanup
        self.vision.dispatch.side_effect = blocked
        try:
            with connect(self.url) as old:
                old_session = self.start(old)
                self.frame(old, old_session)
                self.assertTrue(entered.wait(3))
                self.frame(old, old_session, services.png("red"))
                self.assert_no_observation_effects(self.barrier(old))
            self.assertTrue(disconnected.wait(3), "The connection cleanup did not run while the model was blocked")
        finally:
            release.set()
        with connect(self.url) as new:
            self.frame(new, old_session)
            self.assert_no_observation_effects(self.barrier(new))
            new_session = self.start(new)
            self.frame(new, new_session, services.png("blue"))
            [event] = self.read_through(new, "observer_result")
            self.assertEqual("new connection", event["content"])
            self.assertEqual(new_session, event["session_id"])
            self.assert_no_observation_effects(self.barrier(new))

        self.assertEqual([self.image, services.png("blue")], [
            call.args[0] for call in self.vision.dispatch.call_args_list
        ])

    def test_pending_observation_is_bounded_to_latest_frame(self):
        entered = threading.Event()
        release = threading.Event()

        def blocked(image_data, mime_type, **kwargs):
            if image_data == self.image:
                entered.set()
                if not release.wait(4):
                    raise TimeoutError("fixture gate expired")
                return answer("first frame")
            return answer("latest frame")

        self.vision.dispatch.side_effect = blocked
        latest = services.png("blue")
        with connect(self.url) as connection:
            try:
                session = self.start(connection)
                self.frame(connection, session)
                self.assertTrue(entered.wait(3))
                for image in (services.png("red"), services.png("green"), latest):
                    self.frame(connection, session, image)
                self.assert_no_observation_effects(self.barrier(connection))
                self.vision.dispatch.assert_called_once()
            finally:
                release.set()
            first = self.read_through(connection, "observer_result")[-1]
            last = self.read_through(connection, "observer_result")[-1]
            self.assertEqual(("first frame", "latest frame"), (first["content"], last["content"]))
            self.assert_no_observation_effects(self.stop(connection, session))

        self.assertEqual([self.image, latest], [call.args[0] for call in self.vision.dispatch.call_args_list])

    def test_bad_frame_and_provider_failure_do_not_expose_provider_details(self):
        with connect(self.url) as connection:
            session = self.start(connection)
            self.send(connection, "observer_frame", version=1, session_id=session,
                      content="data:image/png;base64,c3ludGhldGljLW5vbi1pbWFnZQ==")
            [malformed] = self.read_through(connection, "observer_error")
            self.assertEqual("invalid_image", malformed["error_type"])
            self.assertEqual(session, malformed["session_id"])
            self.vision.dispatch.assert_not_called()

            self.vision.dispatch.side_effect = TimeoutError("private fixture failure")
            self.frame(connection, session)
            [failed] = self.read_through(connection, "observer_error")
            self.assertEqual("timeout", failed["error_type"])
            self.assertEqual(session, failed["session_id"])
            self.assertNotIn("private fixture failure", json.dumps(failed))

        self.assert_no_observation_effects([])

    def test_media_bounds_and_unknown_metadata_do_not_reach_vision(self):
        encoded = io.BytesIO()
        Image.new("RGB", (MAX_DIMENSION + 1, 2)).save(encoded, format="PNG")
        with connect(self.url) as connection:
            session = self.start(connection)
            self.frame(connection, session, encoded.getvalue())
            [oversized] = self.read_through(connection, "observer_error")
            self.assertEqual("invalid_image", oversized["error_type"])

            self.send(connection, "observer_frame", version=1, session_id=session,
                      content=data_url(self.image), source_id="local-fixture-source")
            [metadata] = self.read_through(connection, "observer_error")
            self.assertEqual("invalid_request", metadata["error_type"])
            self.assertNotIn("local-fixture-source", json.dumps(metadata))
            self.vision.dispatch.assert_not_called()

            self.vision.dispatch.return_value = answer("line one\nline two " + "x" * 3000)
            self.frame(connection, session)
            [result] = self.read_through(connection, "observer_result")
            self.assertTrue(result["content"].startswith("line one line two "))
            self.assertEqual(1000, len(result["content"]))
            self.vision.dispatch.assert_called_once()
        self.assert_no_observation_effects([])

    def test_observation_requires_the_existing_websocket_authentication(self):
        with mock.patch.object(api_server, "ACCESS_TOKEN", "scoped-observation-fixture"):
            with self.assertRaises(InvalidStatus) as denied:
                with connect(self.url):
                    self.fail("Unauthenticated observation connection opened")
            self.assertEqual(403, denied.exception.response.status_code)

            ticket_response = httpx.post(
                f"http://127.0.0.1:{self.port}/auth/ws-ticket",
                headers={"X-Access-Token": "scoped-observation-fixture"},
                timeout=3,
            )
            self.assertEqual(200, ticket_response.status_code)
            ticket = ticket_response.json()["ticket"]
            with connect(f"{self.url}?ticket={ticket}") as connection:
                session = self.start(connection)
                self.frame(connection, session)
                self.assertEqual(session, self.read_through(connection, "observer_result")[-1]["session_id"])
            with self.assertRaises(InvalidStatus):
                with connect(f"{self.url}?ticket={ticket}"):
                    self.fail("The fixture's WebSocket ticket was reused")

    def test_legacy_observation_is_disabled_and_manual_attachment_chat_tasks_still_work(self):
        release_task = threading.Event()
        manager = TaskManager(lambda: tasks.FakeApiTaskAgent(gate=release_task), enabled=True)
        self.addCleanup(manager.shutdown)
        with mock.patch.object(api_server, "task_manager", manager):
            with httpx.Client(base_url=f"http://127.0.0.1:{self.port}", timeout=3) as http:
                try:
                    created = http.post("/tasks", json={"prompt": "fixture background task"})
                    self.assertEqual(201, created.status_code)
                    task = created.json()["task"]
                    tasks.wait_for_api_status(http, task["id"], "running")

                    with connect(self.url) as connection:
                        session = self.start(connection)
                        self.send(connection, "auto_observe", content=data_url(self.image))
                        self.send(connection, "image", mode="observer", content=data_url(self.image))
                        self.send(connection, "observer_reset")
                        self.assert_no_observation_effects(self.barrier(connection))
                        self.vision.dispatch.assert_not_called()

                        self.send(connection, "image", content=data_url(self.image))
                        attachment = self.read_through(connection, "done")
                        self.assertIn("fixture attachment", [event.get("content") for event in attachment])
                        self.frame(connection, session)
                        self.assertEqual(session, self.read_through(connection, "observer_result")[-1]["session_id"])
                        self.assert_no_observation_effects(self.stop(connection, session))
                        self.send(connection, "text", content="fixture chat message")
                        chat = self.read_through(connection, "done")
                        self.assertIn("fixture chat", [event.get("content") for event in chat])
                finally:
                    release_task.set()
                completed = tasks.wait_for_api_status(http, task["id"], "completed")

        self.assertEqual("task complete", completed["result"])
        self.vision.dispatch.assert_called_once()
        self.agent.process_image.assert_called_once()
        self.assertEqual((self.image, "image/png"), self.agent.process_image.call_args.args)
        self.agent.chat.assert_called_once()
        self.agent.add_observation_to_context.assert_not_called()


class SerializedObservationSendTests(unittest.IsolatedAsyncioTestCase):
    async def test_commit_guard_is_checked_after_waiting_for_socket_send_lock(self):
        transport = mock.Mock()
        transport.send_json = mock.AsyncMock()
        socket = api_server._SerializedWebSocket(transport)
        attempting = asyncio.Event()
        current = True
        frame = {"type": "observer_result", "content": "discarded fixture"}

        async def queue_result():
            attempting.set()
            return await socket.send_json_if(frame, lambda: current)

        async with socket._send_lock:
            pending = asyncio.create_task(queue_result())
            await asyncio.wait_for(attempting.wait(), timeout=2)
            current = False

        self.assertFalse(await asyncio.wait_for(pending, timeout=2))
        transport.send_json.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
