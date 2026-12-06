import copy
import json
import http.server
import pickle
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
from openai import OpenAI

from config import config
from core.agent import EchoAgent
from core.context_assembly import ContextAssembler
from core.memory import InMemoryMemoryManager, MemoryManager
from core.rag_service import RAGService
from core.tasks import TaskManager
import test_demand_driven_retrieval as discovery_fixtures
import test_tool_confirmation as confirmation_fixtures
from test_demand_driven_retrieval import _tool_response
from test_one_shot_tasks import FakeTaskAgent, wait_for_status


def tool_turn(ids=('a', 'b'), *, complete=True):
    return [
        {'role': 'user', 'content': 'earlier request'},
        {'role': 'assistant', 'content': None, 'tool_calls': [
            {'id': i, 'type': 'function', 'function': {'name': 'demo', 'arguments': 'x' * 500}}
            for i in ids
        ]},
        *[{'role': 'tool', 'tool_call_id': i, 'content': 'result' * 100}
          for i in (ids if complete else ids[:1])],
        {'role': 'assistant', 'content': 'finished'},
    ]


def observation_agent():
    agent = EchoAgent.__new__(EchoAgent)
    agent.memory = InMemoryMemoryManager()
    agent.l0_max_items = 60
    agent.l0_aggregate_size = 4
    agent.l1_max_items = 20
    agent.ref_cooldown_turns = 3
    return agent


class ContextBoundaryTests(unittest.TestCase):
    def test_current_user_tool_loop_trims_earlier_completed_rounds(self):
        agent, tool = discovery_fixtures.ToolDiscoveryTests()._agent([
            _tool_response('demo_operation', {'value': 'first'}, 'first-call'),
            _tool_response('demo_operation', {'value': 'second'}, 'second-call'),
            types.SimpleNamespace(content='done', tool_calls=[]),
        ])
        captured = []
        original = agent.llm.chat_completion_with_tools
        def capture(messages, **kwargs):
            captured.append(copy.deepcopy(messages))
            return original(messages, **kwargs)
        agent.llm.chat_completion_with_tools = capture
        tool.execute = lambda **kwargs: json.dumps({'ok': True, 'message': kwargs['value'] + 'x' * 4000})
        agent.context_assembler = ContextAssembler(9000)
        session = [{'role': 'system', 'content': 'base'}, {'role': 'user', 'content': 'current request'}]
        with mock.patch.object(config, 'TOOL_DISCOVERY_MODE', 'full'), \
             mock.patch.object(config, 'CONTEXT_ASSEMBLY_MODE', 'new'), \
             mock.patch.object(config, 'CONTEXT_COMPRESSION_MODE', 'trim'):
            result = agent._run_tool_loop(session)
        self.assertEqual('done', result['text_response'])
        last = captured[-1]
        self.assertEqual(['second-call'], [m['tool_call_id'] for m in last if m['role'] == 'tool'],
                         [(m['role'], len(str(m.get('content')))) for m in last])
        self.assertEqual(['second-call'], [c['id'] for m in last for c in m.get('tool_calls', [])])
        self.assertIn('current request', str(last))
        self.assertLessEqual(ContextAssembler()._message_chars(last), 9000)

    def test_session_without_base_system_removes_whole_old_turn(self):
        latest = {'role': 'user', 'content': 'latest'}
        result = ContextAssembler(200).assemble([*tool_turn(), latest], compression_mode='trim')
        self.assertEqual([latest], [m for m in result.messages if m['role'] != 'system'])
        self.assertFalse(result.diagnostics.over_budget)

    def test_pending_confirmation_survives_compression_and_rechecks_on_resume(self):
        tool = confirmation_fixtures._CountingProtectedTool()
        kwargs = {'path': 'synthetic.txt', 'content': 'frozen-' + 'x' * 3000}
        agent = confirmation_fixtures.ToolConfirmationTests()._agent([tool], [
            confirmation_fixtures._tool_response((tool.name, json.dumps(kwargs))),
            confirmation_fixtures._text_response('done'),
        ])
        agent.context_assembler = ContextAssembler(1800)
        events = []
        session = [{'role': 'system', 'content': 'base'}, *tool_turn(),
                   {'role': 'user', 'content': 'latest'}]
        with mock.patch.object(config, 'CONTEXT_ASSEMBLY_MODE', 'new'), \
             mock.patch.object(config, 'CONTEXT_COMPRESSION_MODE', 'trim'):
            pending = agent._run_tool_loop(session, event_sink=events.append, confirmation_owner='owner')
            identifier = pending['pending_confirmation']['confirmation_id']
            self.assertEqual([], tool.calls)
            self.assertEqual(kwargs, agent._pending_confirmations[identifier].frozen_kwargs)
            reply = ''.join(agent.resolve_tool_confirmation(identifier, True, 'owner', event_sink=events.append))
        self.assertEqual('done', reply)
        self.assertEqual([kwargs], tool.calls)
        self.assertNotIn('earlier request', str(agent.llm.messages[0]))
        resumed = agent.llm.messages[-1]
        call_message = next(m for m in resumed if m.get('tool_calls'))
        self.assertEqual(kwargs, json.loads(call_message['tool_calls'][0]['function']['arguments']))
        self.assertEqual(1, len([m for m in resumed if m.get('role') == 'tool']))
        diagnostics = [e for e in events if e.get('event') == 'context_assembled']
        self.assertEqual(2, len(diagnostics))
        self.assertTrue(diagnostics[-1]['over_budget'])
        self.assertNotIn(kwargs['content'], json.dumps(events))

    def test_complete_parallel_turn_removed_without_orphans_and_without_input_mutation(self):
        session = [{'role': 'system', 'content': 'base'}, *tool_turn(),
                   {'role': 'system', 'content': 'policy'},
                   {'role': 'user', 'content': 'latest'}]
        original = copy.deepcopy(session)
        result = ContextAssembler(300).assemble(session, compression_mode='trim')
        self.assertFalse(result.diagnostics.over_budget)
        self.assertTrue(result.diagnostics.compressed)
        self.assertEqual(original, session)
        self.assertEqual(['base', 'policy', 'latest'], [
            m['content'] for m in result.messages if '上下文预算' not in str(m['content'])])

    def test_incomplete_duplicate_and_orphan_groups_remain_intact(self):
        for turn in (tool_turn(complete=False), tool_turn(('a', 'a')),
                     [{'role': 'user', 'content': 'old'},
                      {'role': 'tool', 'tool_call_id': 'orphan', 'content': 'x' * 900}]):
            with self.subTest(turn=turn):
                session = [{'role': 'system', 'content': 'base'}, *turn,
                           {'role': 'user', 'content': 'latest'}]
                result = ContextAssembler(200).assemble(session, compression_mode='trim')
                self.assertEqual(session, result.messages)
                self.assertTrue(result.diagnostics.over_budget)

    def test_latest_turn_and_frozen_arguments_are_preserved_and_counted(self):
        session = [{'role': 'system', 'content': 'base'}, *tool_turn()]
        result = ContextAssembler(200).assemble(session, compression_mode='trim')
        self.assertEqual(session, result.messages)
        self.assertGreater(result.diagnostics.char_count, 2000)
        args_only = [{'role': 'system', 'content': 'base'},
                     {'role': 'user', 'content': 'current'}, tool_turn()[1]]
        result = ContextAssembler(200).assemble(args_only, compression_mode='trim')
        self.assertTrue(result.diagnostics.over_budget)

    def test_budget_checked_on_each_tool_model_decision(self):
        agent, _ = discovery_fixtures.ToolDiscoveryTests()._agent([
            _tool_response('demo_operation', {'value': 'read'}, 'fresh'),
            types.SimpleNamespace(content='done', tool_calls=[]),
        ])
        agent.context_assembler = ContextAssembler(4000)
        session = [{'role': 'system', 'content': 'base'}, *tool_turn(),
                   {'role': 'user', 'content': 'latest'}]
        events = []
        with mock.patch.object(config, 'CONTEXT_ASSEMBLY_MODE', 'new'), \
             mock.patch.object(config, 'CONTEXT_COMPRESSION_MODE', 'trim'):
            result = agent._run_tool_loop(session, event_sink=events.append)
        self.assertEqual('done', result['text_response'])
        self.assertEqual(2, len([e for e in events if e.get('event') == 'context_assembled']))


class ObservationBoundaryTests(unittest.TestCase):
    def test_legacy_observation_without_id_is_not_duplicated(self):
        agent = observation_agent()
        agent.memory.add_l0_observation({'description': 'legacy scene'})
        prompt = agent._build_layered_memory_prompt('legacy scene', True, allow_l0=True)
        self.assertEqual(1, prompt.count('legacy scene'))

    def test_recent_three_chronological_and_no_authoritative_fact_claim(self):
        agent = observation_agent()
        for i in range(5):
            agent.memory.add_l0_observation({'id': str(i), 'time': f'10:0{i}',
                                             'description': f'scene-{i}'})
        prompt = agent._build_layered_memory_prompt('', True, allow_l0=True)
        self.assertNotIn('scene-1', prompt)
        self.assertLess(prompt.index('scene-2'), prompt.index('scene-3'))
        self.assertLess(prompt.index('scene-3'), prompt.index('scene-4'))
        self.assertNotIn('最高事实优先级', prompt)
        self.assertIn('最新', prompt)

    def test_ignored_empty_large_and_disabled_observations(self):
        agent = observation_agent()
        for i, description in enumerate(['IGNORE private', '', 'a' * 5000, 'b' * 5000, 'c' * 5000]):
            agent.memory.add_l0_observation({'id': str(i), 'description': description})
        prompt = agent._build_layered_memory_prompt('', True, allow_l0=True)
        self.assertLessEqual(len(prompt), 1800)
        self.assertIn('[truncated]', prompt)
        self.assertNotIn('private', prompt)
        self.assertIsNone(agent._build_layered_memory_prompt('', False, allow_l0=True))
        self.assertIsNone(agent._build_layered_memory_prompt('', True, allow_l0=False))

    def test_aggregation_keeps_recent_window_without_losing_older_observations(self):
        agent = observation_agent()
        for i in range(7):
            agent.add_observation_to_context(f'scene-{i}')
        self.assertEqual(['scene-4', 'scene-5', 'scene-6'],
                         [e['description'] for e in agent.memory.get_l0()])
        self.assertEqual(4, len(agent.memory.get_l1()[0]['source_ids']))
        self.assertIn('scene-0', str(agent.memory.get_l1()))

    def test_historical_recall_cooldown_and_no_duplicate_recent_content(self):
        agent = observation_agent()
        agent.memory.add_l0_observation({'id': 'old', 'description': 'alpha'})
        for i in range(3):
            agent.memory.add_l0_observation({'id': str(i), 'description': f'beta{i}'})
        first = agent._build_layered_memory_prompt('alpha', True, allow_l0=True)
        second = agent._build_layered_memory_prompt('alpha', True, allow_l0=True)
        self.assertIn('alpha', first)
        self.assertNotIn('alpha', second)
        recent = agent._build_layered_memory_prompt('beta2', True, allow_l0=True)
        self.assertEqual(1, recent.count('beta2'))


class FakeEmbeddings:
    def __init__(self):
        self.calls = []
        self.fail_at = None
        self.invalid = None

    def create(self, *, input, model):
        self.calls.append(list(input))
        if len(self.calls) == self.fail_at:
            raise RuntimeError('private-provider-error')
        data = [types.SimpleNamespace(index=i, embedding=[float(i + 1), 1.0])
                for i in range(len(input))]
        if self.invalid == 'count':
            data = []
        elif self.invalid == 'dimension' and len(data) > 1:
            data[0].embedding = [1.0]
        elif self.invalid == 'nan':
            data[0].embedding = [float('nan'), 1.0]
        elif self.invalid == 'duplicate' and len(data) > 1:
            data[0].index = data[1].index
        return types.SimpleNamespace(data=list(reversed(data)))


class KnowledgeBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.embed = FakeEmbeddings()
        self.client = types.SimpleNamespace(embeddings=self.embed)
        self.path = Path(self.temp.name)

    def service(self):
        return RAGService(base_dir=self.path, client=self.client, batch_size=2, batch_chars=900)

    def corpus(self, count=5, content='content'):
        (self.path / 'raw_data.json').write_text(json.dumps([
            {'title': 'page', 'url': 'https://example.invalid', 'sections': [
                {'heading': f'section-{i}', 'content': content} for i in range(count)]}
        ]), encoding='utf-8')

    def test_missing_corpus_and_startup_with_raw_corpus_do_not_upload(self):
        service = self.service()
        self.assertEqual([], service.search('query'))
        self.corpus()
        self.assertEqual([], self.service().chunks)
        self.assertEqual([], self.embed.calls)

    def test_batches_order_validation_and_project_paths(self):
        self.corpus()
        service = self.service()
        self.assertTrue(service.build_index())
        self.assertEqual([2, 2, 1], [len(c) for c in self.embed.calls])
        self.assertEqual([1, 2, 1, 2, 1], service.embeddings[:, 0].tolist())
        self.assertEqual(5, len(self.service().chunks))
        with mock.patch.object(config, 'PROJECT_ROOT', self.temp.name):
            rooted = RAGService(client=self.client)
        self.assertEqual(str(self.path / 'data' / 'knowledge_base' / 'terraria'), rooted.base_dir)

    def test_large_sections_are_split_and_requests_bounded(self):
        self.corpus(2, '字' * 3000)
        service = self.service()
        self.assertTrue(service.build_index())
        self.assertGreater(len(service.chunks), 2)
        self.assertTrue(all(len(c) <= 2 and sum(map(len, c)) <= 900 for c in self.embed.calls))
        self.assertEqual('字' * 6000, ''.join(c['text'] for c in service.chunks))

    def test_failed_batch_and_atomic_replace_preserve_old_snapshot_and_retry(self):
        for failure in ('batch', 'replace'):
            with self.subTest(failure=failure):
                self.corpus(1, 'original')
                service = self.service()
                self.assertTrue(service.build_index())
                old_disk = Path(service.index_path).read_bytes()
                old_chunks = copy.deepcopy(service.chunks)
                self.corpus(5, 'replacement')
                self.embed.fail_at = len(self.embed.calls) + 2 if failure == 'batch' else None
                with mock.patch('core.rag_service.os.replace', side_effect=OSError('private')) if failure == 'replace' else mock.patch('builtins.print'):
                    self.assertFalse(service.build_index())
                self.assertEqual(old_chunks, service.chunks)
                self.assertEqual(old_disk, Path(service.index_path).read_bytes())
                self.assertEqual('index_build_failed', service.last_error)
                self.assertEqual([], list(self.path.glob('*.tmp')))
                self.embed.fail_at = None
                self.assertTrue(service.build_index())
                self.assertIsNone(service.last_error)
                self.assertEqual(5, len(service.chunks))

    def test_invalid_vectors_never_publish_an_index(self):
        self.corpus(2)
        for invalid in ('count', 'dimension', 'nan', 'duplicate'):
            with self.subTest(invalid=invalid):
                self.embed.invalid = invalid
                service = self.service()
                self.assertFalse(service.build_index())
                self.assertEqual([], service.chunks)
                self.assertFalse(Path(service.index_path).exists())

    def test_corrupt_local_index_is_unavailable_until_explicit_rebuild(self):
        (self.path / 'knowledge_index.pkl').write_bytes(b'invalid local index')
        service = self.service()
        self.assertEqual('invalid_index', service.last_error)
        self.assertEqual([], self.embed.calls)
        self.corpus(1)
        self.assertTrue(service.build_index())
        self.assertIsNone(service.last_error)

    def test_batch_dimensions_must_agree_before_publishing(self):
        self.corpus(3)
        service = self.service()
        original = self.embed.create
        def changing_dimensions(**kwargs):
            response = original(**kwargs)
            if len(self.embed.calls) == 2:
                response.data[0].embedding = [1.0, 2.0, 3.0]
            return response
        self.embed.create = changing_dimensions
        self.assertFalse(service.build_index())
        self.assertFalse(Path(service.index_path).exists())

    def test_real_loopback_embedding_protocol_failure_retains_snapshot_and_recovers(self):
        requests = []
        failure_at = [None]
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def do_POST(self):
                payload = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                requests.append(payload)
                failure = len(requests) == failure_at[0]
                data = {'error': {'message': 'private synthetic provider detail'}} if failure else {
                    'object': 'list', 'model': 'fixture',
                    'data': [{'object': 'embedding', 'index': i, 'embedding': [1.0, 2.0]}
                             for i in range(len(payload['input']))]}
                body = json.dumps(data).encode()
                self.send_response(503 if failure else 200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with OpenAI(api_key='synthetic', base_url=f'http://127.0.0.1:{server.server_port}/v1',
                        max_retries=0, timeout=2) as client:
                service = RAGService(base_dir=self.path, client=client, batch_size=2)
                self.corpus(1, 'old')
                self.assertTrue(service.build_index())
                before = Path(service.index_path).read_bytes()
                self.corpus(5, 'new')
                failure_at[0] = len(requests) + 2
                self.assertFalse(service.build_index())
                self.assertEqual(3, len(requests))
                self.assertEqual(before, Path(service.index_path).read_bytes())
                self.assertEqual('old', service.chunks[0]['text'])
                failure_at[0] = None
                self.assertTrue(service.build_index())
                self.assertEqual([1, 2, 2, 2, 2, 1], [len(r['input']) for r in requests])
                self.assertEqual(5, len(service.chunks))
                self.assertTrue(service.search('query'))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_legacy_local_index_and_query_failure_degrade_without_losing_index(self):
        chunks = [{'text': 'legacy', 'metadata': {'source': 'p', 'section': 's', 'url': ''}}]
        (self.path / 'knowledge_index.pkl').write_bytes(pickle.dumps({
            'chunks': chunks, 'embeddings': np.array([[1.0, 1.0]], dtype='float32')}))
        service = self.service()
        self.assertEqual(chunks, service.chunks)
        self.embed.fail_at = 1
        self.assertEqual([], service.search('query'))
        self.assertEqual(chunks, service.chunks)
        agent = EchoAgent.__new__(EchoAgent)
        agent.rag = service
        self.assertEqual('degraded', agent.capability_status()['knowledge']['status'])
        self.embed.fail_at = None
        self.assertEqual('legacy', service.search('query')[0]['text'])

    def test_legacy_history_preserves_l3_l4_and_unknown_fields(self):
        path = self.path / 'history.json'
        legacy = {'messages': [{'role': 'user', 'content': 'old'}],
                  'memory_layers': {'L3_knowledge': [{'text': 'reserved'}],
                                    'L4_profile': [{'preference': 'legacy'}], 'custom': [42]},
                  'future': {'value': 42}}
        path.write_text(json.dumps(legacy), encoding='utf-8')
        with mock.patch.object(config, 'LEGACY_HISTORY_FILE', ''):
            memory = MemoryManager(str(path))
        memory.add_message('assistant', 'new')
        memory.flush()
        loaded = json.loads(path.read_text(encoding='utf-8'))
        self.assertEqual(legacy['memory_layers']['L3_knowledge'], loaded['memory_layers']['L3_knowledge'])
        self.assertEqual(legacy['memory_layers']['L4_profile'], loaded['memory_layers']['L4_profile'])
        self.assertEqual([42], loaded['memory_layers']['custom'])
        self.assertEqual({'value': 42}, loaded['future'])
        self.assertEqual([], memory.get_l0())

    def test_local_history_recall_works_when_embedding_provider_raises(self):
        memory = InMemoryMemoryManager()
        memory.add_message('user', 'Aurora deployment uses staging')
        memory.add_message('assistant', 'acknowledged')
        with mock.patch('core.rag_service.OpenAI', side_effect=RuntimeError('offline')) as provider:
            matches = memory.search_conversation('Aurora')
        self.assertTrue(matches)
        provider.assert_not_called()

    def test_backend_restart_has_no_records_or_automatic_execution(self):
        first = TaskManager(lambda: FakeTaskAgent(), enabled=True)
        self.addCleanup(first.shutdown)
        task = first.create_task(prompt='read synthetic input')
        wait_for_status(first, task['id'], ['completed'])
        first.shutdown()
        factory = mock.Mock()
        second = TaskManager(factory, enabled=True)
        self.addCleanup(second.shutdown)
        self.assertEqual([], second.list_tasks())
        factory.assert_not_called()
