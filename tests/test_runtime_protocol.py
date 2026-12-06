"""Real local HTTP/WS checks; the model is a gated in-process fixture."""
import socket
import threading
import time
import unittest
import types
from unittest import mock

import httpx
import uvicorn
from websockets.sync.client import connect

import api_server
from core.agent import EchoAgent


class GatedAgent:
    _sanitize_trace_value = EchoAgent._sanitize_trace_value
    def __init__(self):
        self.started = threading.Event()
        self.release = threading.Event()
        self.finished = threading.Event()
        self.calls = []
        self.cancelled = []
        self.cleared = []
        self.visual_control_manager = None

    def chat(self, prompt, **kwargs):
        self.calls.append(prompt)
        self.started.set()
        self.release.wait(4)
        try:
            kwargs['event_sink']({'type': 'trace_event', 'event': 'fixture', 'message': 'ready'})
            yield 'a complete sentence.'
        finally:
            self.finished.set()

    def resolve_tool_confirmation(self, *args, **kwargs):
        yield 'confirmed'

    def has_pending_confirmation(self, owner):
        return False

    def cancel_pending_confirmations(self, owner):
        self.cancelled.append(owner)
        return 0

    def clear_discovered_tools(self, owner):
        self.cleared.append(owner)


class RuntimeProtocolTests(unittest.TestCase):
    def setUp(self):
        self.agent = GatedAgent()
        self.patch = mock.patch.multiple(api_server, agent=self.agent, ACCESS_TOKEN='', ADMIN_TOKEN='')
        self.patch.start()
        self.sock = socket.socket()
        self.sock.bind(('127.0.0.1', 0))
        self.port = self.sock.getsockname()[1]
        self.server = uvicorn.Server(uvicorn.Config(api_server.app, log_level='error', lifespan='off'))
        self.thread = threading.Thread(target=self.server.run, kwargs={'sockets': [self.sock]}, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 3
        while not self.server.started and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertTrue(self.server.started)
        self.url = f'ws://127.0.0.1:{self.port}/ws/chat'

    def tearDown(self):
        self.agent.release.set()
        self.server.should_exit = True
        self.thread.join(5)
        self.sock.close()
        self.patch.stop()
        self.assertFalse(self.thread.is_alive())

    def test_slow_chat_keeps_health_and_other_socket_responsive(self):
        import json
        with connect(self.url) as first, connect(self.url) as second:
            first.send(json.dumps({'type': 'text', 'content': 'first', 'enable_tts': False}))
            self.assertTrue(self.agent.started.wait(1))
            response = httpx.get(f'http://127.0.0.1:{self.port}/health', timeout=.7)
            self.assertEqual(200, response.status_code)
            second.send(json.dumps({'type': 'tool_confirmation', 'approved': 'invalid'}))
            event = json.loads(second.recv(timeout=.7))
            self.assertEqual('invalid_confirmation_message', event['error_type'])
            second.send(json.dumps({'type': 'text', 'content': 'second'}))
            time.sleep(.1)
            self.assertEqual(['first'], self.agent.calls)
            self.agent.release.set()
            events = []
            while not events or events[-1]['type'] != 'done':
                events.append(json.loads(first.recv(timeout=2)))
            self.assertEqual(['trace_event', 'chunk', 'done'], [e['type'] for e in events])
            while json.loads(second.recv(timeout=2))['type'] != 'done':
                pass
            self.assertEqual(['first', 'second'], self.agent.calls)

    def test_disconnect_cleans_owner_before_model_returns(self):
        import json
        with connect(self.url) as first:
            first.send(json.dumps({'type': 'text', 'content': 'disconnect me'}))
            self.assertTrue(self.agent.started.wait(1))
            closing = threading.Thread(target=first.close, daemon=True)
            closing.start()
            deadline = time.monotonic() + .7
            while not self.agent.cancelled and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(self.agent.cancelled, 'disconnect was not detected while provider was blocked')
            self.assertEqual(self.agent.cancelled, self.agent.cleared)
            self.agent.release.set()
            closing.join(2)
            self.assertTrue(self.agent.finished.wait(1))

    def test_tts_sends_audio_while_next_model_chunk_is_blocked(self):
        import json
        synthesized = threading.Event()
        def chat(agent, prompt, **kwargs):
            yield 'This is a full sentence.'
            agent.started.set()
            agent.release.wait(3)
            yield 'finish'
        async def synthesize(text):
            synthesized.set()
            return 'ZmFrZQ=='
        self.agent.chat = types.MethodType(chat, self.agent)
        with mock.patch.object(api_server.tts_service, 'text_to_speech', side_effect=synthesize):
            with connect(self.url) as connection:
                connection.send(json.dumps({'type': 'text', 'content': 'tts', 'enable_tts': True}))
                self.assertTrue(self.agent.started.wait(1))
                events = []
                while not events or events[-1]['type'] != 'audio_stream':
                    events.append(json.loads(connection.recv(timeout=.7)))
                self.assertTrue(synthesized.is_set())
                self.assertFalse(self.agent.release.is_set())
                self.agent.release.set()
                while json.loads(connection.recv(timeout=2))['type'] != 'done':
                    pass

    def test_stream_failure_without_tts_keeps_connection_usable(self):
        import json
        def broken(*args, **kwargs):
            raise RuntimeError('fixture failed')
        self.agent.chat = broken
        with connect(self.url) as connection:
            connection.send(json.dumps({'type': 'text', 'content': 'fail', 'enable_tts': False}))
            while json.loads(connection.recv(timeout=1))['type'] != 'error':
                pass
            connection.send(json.dumps({'type': 'tool_confirmation', 'approved': 'invalid'}))
            self.assertEqual('invalid_confirmation_message', json.loads(connection.recv(timeout=1))['error_type'])


if __name__ == '__main__':
    unittest.main()
