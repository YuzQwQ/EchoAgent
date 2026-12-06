"""Actual local HTTP/WS transport with real Agent/service boundaries and fake providers."""
import base64
import json
import threading
import types
import unittest
import asyncio
from unittest import mock

import httpx
from websockets.sync.client import connect
import api_server
from core.agent import EchoAgent
from core.observer import ObserverState
from core.service_errors import ServiceError
from core.tools.base import ToolRegistry
from tests import test_runtime_protocol as protocol
from tests import test_service_failure_contract as services
from tests import test_local_tools as local
from tests import test_tool_confirmation as confirmations


class ErrorObservationProtocolTests(unittest.TestCase):
    setUp = protocol.RuntimeProtocolTests.setUp
    tearDown = protocol.RuntimeProtocolTests.tearDown

    def _read_until(self, connection, predicate):
        events = []
        while len(events) < 60:
            event = json.loads(connection.recv(timeout=2))
            events.append(event)
            if predicate(event):
                return events
        self.fail('Expected terminal event not received')

    def _observe(self, connection, source='same-source'):
        connection.send(json.dumps({'type': 'image', 'mode': 'observer',
            'content': base64.b64encode(services.png('black')).decode('ascii'),
            'source_id': source, 'game_context': {'name': 'General'}}))

    def test_real_agent_partial_stream_errors_without_done_or_assistant_commit(self):
        model = services.llm()
        agent = local.LocalTextToolTests()._make_agent(model)
        agent.tools = ToolRegistry()
        def stream():
            yield services.chunk('<response>' + 'visible partial answer ' * 12)
            raise TimeoutError('private provider body')
        model.client.chat.completions.create.side_effect = lambda **kwargs: stream()
        self.agent.chat = agent.chat
        with connect(self.url) as connection:
            connection.send(json.dumps({'type': 'text', 'content': 'hello'}))
            events = self._read_until(connection, lambda event: event['type'] == 'error')
            self.assertNotIn('done', [event['type'] for event in events])
            self.assertIn('chunk', [event['type'] for event in events])
            self.assertEqual('timeout', events[-1]['error_type'])
            self.assertTrue(events[-1]['partial'])
            self.assertFalse(events[-1]['retryable'])
            self.assertNotIn('private provider body', str(events))
            self.assertEqual(['user'], [item['role'] for item in agent.memory.messages])
            connection.send(json.dumps({'type': 'tool_confirmation', 'approved': 'invalid'}))
            self.assertEqual('invalid_confirmation_message', json.loads(connection.recv(timeout=1))['error_type'])

    def test_real_tool_decision_error_never_calls_fallback(self):
        model = services.llm()
        model.client.chat.completions.create.side_effect = RuntimeError('private body')
        agent = local.LocalTextToolTests()._make_agent(model)
        self.agent.chat = agent.chat
        with connect(self.url) as connection:
            connection.send(json.dumps({'type': 'text', 'content': 'hello'}))
            events = self._read_until(connection, lambda event: event['type'] == 'error')
        self.assertNotIn('chunk', [event['type'] for event in events])
        self.assertNotIn('done', [event['type'] for event in events])
        self.assertEqual(1, model.client.chat.completions.create.call_count)
        self.assertEqual(['user'], [item['role'] for item in agent.memory.messages])

    def test_tts_warning_preserves_text_and_completion(self):
        def chat(*args, **kwargs):
            yield 'a sufficiently long complete sentence.'
            yield 'another sufficiently long complete sentence.'
        self.agent.chat = chat
        with mock.patch.object(api_server.tts_service, 'text_to_speech', new_callable=mock.AsyncMock) as synthesize:
            synthesize.side_effect = ServiceError('tts', 'timeout', retryable=True)
            with connect(self.url) as connection:
                connection.send(json.dumps({'type': 'text', 'content': 'hello', 'enable_tts': True}))
                events = self._read_until(connection, lambda event: event['type'] == 'done')
            self.assertEqual(1, synthesize.await_count)
        self.assertIn('warning', [event['type'] for event in events])
        self.assertNotIn('error', [event['type'] for event in events])
        self.assertEqual(2, sum(event['type'] == 'chunk' for event in events))

    def test_slow_tts_does_not_delay_text_done_or_next_control_message(self):
        cancelled = threading.Event()
        async def synthesize(text):
            try:
                await asyncio.sleep(10)
            finally:
                cancelled.set()
        self.agent.chat = lambda *args, **kwargs: iter(('a complete sentence for synthesis.',))
        with mock.patch.object(api_server.tts_service, 'text_to_speech', side_effect=synthesize):
            with connect(self.url) as connection:
                connection.send(json.dumps({'type': 'text', 'content': 'hello', 'enable_tts': True}))
                self._read_until(connection, lambda event: event['type'] == 'done')
                connection.send(json.dumps({'type': 'tool_confirmation', 'approved': 'invalid'}))
                self.assertEqual('invalid_confirmation_message', json.loads(connection.recv(timeout=1))['error_type'])
                connection.send(json.dumps({'type': 'text', 'content': 'next', 'enable_tts': False}))
                self._read_until(connection, lambda event: event['type'] == 'done')
                self.assertTrue(cancelled.is_set())

    def test_tts_backlog_is_bounded_and_does_not_block_text(self):
        async def synthesize(text):
            await asyncio.sleep(10)
        self.agent.chat = lambda *args, **kwargs: iter(['a sufficiently long sentence.'] * 40)
        with mock.patch.object(api_server.tts_service, 'text_to_speech', side_effect=synthesize):
            with connect(self.url) as connection:
                connection.send(json.dumps({'type': 'text', 'content': 'hello', 'enable_tts': True}))
                events = self._read_until(connection, lambda event: event['type'] == 'done')
        self.assertEqual(40, sum(event['type'] == 'chunk' for event in events))
        self.assertEqual(1, sum(event.get('error_type') == 'audio_queue_full' for event in events))
        self.assertNotIn('error', [event['type'] for event in events])

    def test_ws_first_frame_two_owners_reset_and_source_switch(self):
        vision = mock.Mock()
        count = [0]
        def analyze(*args, **kwargs):
            count[0] += 1
            return json.dumps({'description': f'scene-{count[0]} API Key error 操作失败', 'category': 'NOTICE'})
        vision.analyze_image.side_effect = analyze
        self.agent.add_observation_to_context = mock.Mock()
        with mock.patch.object(api_server, 'vision_service', vision):
            with connect(self.url) as first, connect(self.url) as second:
                for socket, source, expected in ((first, 'A', None), (second, 'A', None),
                    (first, 'A', 'scene-1 API Key error 操作失败'), (first, 'B', None)):
                    self._observe(socket, source)
                    self._read_until(socket, lambda event: event.get('event') == 'observer_record')
                    self.assertEqual(expected, vision.analyze_image.call_args.kwargs['previous_context'])
                first.send(json.dumps({'type': 'observer_reset'}))
                self._observe(first, 'B')
                self._read_until(first, lambda event: event.get('event') == 'observer_record')
                self.assertIsNone(vision.analyze_image.call_args.kwargs['previous_context'])
            with connect(self.url) as replacement:
                self._observe(replacement, 'B')
                self._read_until(replacement, lambda event: event.get('event') == 'observer_record')
                self.assertIsNone(vision.analyze_image.call_args.kwargs['previous_context'])
        self.assertEqual(6, vision.analyze_image.call_count)

    def test_reset_received_during_model_call_discards_late_observation(self):
        vision = mock.Mock()
        entered, release, reset_received = threading.Event(), threading.Event(), threading.Event()
        original_reset = ObserverState.reset_context
        def reset(state):
            original_reset(state)
            if entered.is_set():
                reset_received.set()
        def blocked(*args, **kwargs):
            entered.set()
            release.wait(2)
            return '{"description":"obsolete","category":"NOTICE"}'
        vision.analyze_image.side_effect = blocked
        self.agent.add_observation_to_context = mock.Mock()
        with mock.patch.object(api_server, 'vision_service', vision), mock.patch.object(ObserverState, 'reset_context', reset):
            with connect(self.url) as connection:
                try:
                    self._observe(connection)
                    self.assertTrue(entered.wait(1))
                    self._observe(connection)  # This old-source frame is queued behind the blocked call.
                    connection.send(json.dumps({'type': 'observer_reset'}))
                    self.assertTrue(reset_received.wait(1), 'Reset was blocked behind model work')
                finally:
                    release.set()
                connection.send(json.dumps({'type': 'tool_confirmation', 'approved': 'invalid'}))
                events = self._read_until(connection, lambda event: event['type'] == 'tool_confirmation_error')
                self.assertFalse(any(event.get('event') == 'observer_record' for event in events))
        self.agent.add_observation_to_context.assert_not_called()
        self.assertEqual(1, vision.analyze_image.call_count)

    def test_health_exposes_optional_degradation_without_new_observe_route(self):
        response = httpx.get(f'http://127.0.0.1:{self.port}/health', timeout=1)
        self.assertEqual('ok', response.json()['status'])
        capabilities = response.json()['capabilities']
        self.assertEqual('unavailable', capabilities['knowledge']['status'])
        self.assertEqual('empty_index', capabilities['knowledge']['reason'])
        self.assertFalse(capabilities['tts']['automatic_fallback'])
        self.assertEqual(404, httpx.post(f'http://127.0.0.1:{self.port}/observe', timeout=1).status_code)


if __name__ == '__main__':
    unittest.main()
