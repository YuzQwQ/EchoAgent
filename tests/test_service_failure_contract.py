import io
import json
import types
import unittest
from unittest import mock

import httpx
from PIL import Image
from config import config
from core.agent import EchoAgent
from core.llm_service import LLMService
from core.observer import ObservationRequest, ObserverChangeDetector, ObserverPipeline, ObserverState
from core.tools.base import ToolRegistry
from core.vision_service import VisionService
from core.vision_service import observer_prompt
from core.service_errors import ServiceError
from core.tts_service import TTSService
from tests import test_local_tools as local
from tests import test_tool_confirmation as confirmation


def response(text='ok'):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=text, tool_calls=[]))])


def chunk(text):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(delta=types.SimpleNamespace(content=text))])


def llm():
    service = LLMService.__new__(LLMService)
    service.client = mock.Mock()
    service.model = 'fixture'
    return service


def png(color, patch=None):
    image = Image.new('RGB', (160, 90), color)
    if patch:
        image.paste(patch[0], patch[1])
    stream = io.BytesIO()
    image.save(stream, 'PNG')
    return stream.getvalue()


class ServiceFailureContractTests(unittest.TestCase):
    def test_background_task_retains_service_error_type(self):
        from core.tasks import TaskManager
        from tests import test_one_shot_tasks as tasks
        manager = TaskManager(lambda: tasks.FakeTaskAgent(error=ServiceError('llm', 'timeout')), enabled=True)
        try:
            task = manager.create_task('fixture')
            failed = tasks.wait_for_status(manager, task['id'], {'failed'})
            self.assertEqual('timeout', failed['error_type'])
            self.assertEqual('', failed['result'])
        finally:
            manager.shutdown()

    def test_agent_shutdown_closes_owned_shared_clients(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.llm, agent.vision = llm(), llm()
        agent.memory = mock.Mock()
        agent.rag = None
        agent.shutdown(timeout=0)
        agent.llm.client.close.assert_called_once()
        agent.vision.client.close.assert_called_once()
        agent.memory.flush.assert_called_once()

    def test_manual_error_dialog_image_is_success_and_failed_vision_adds_no_memory(self):
        agent = local.LocalTextToolTests()._make_agent(llm())
        agent.tools = ToolRegistry()
        agent.vision = mock.Mock()
        agent.vision.analyze_image.return_value = '软件提示 API Key error，操作失败'
        agent.llm.chat_stream = mock.Mock(return_value=iter(['<response>截图显示错误</response>']))
        self.assertIn('截图显示错误', ''.join(agent.process_image(b'fixture', 'image/png', allow_behavior_memory=False)))
        self.assertEqual(['user', 'assistant'], [item['role'] for item in agent.memory.messages])
        agent.memory.messages.clear()
        agent.vision.analyze_image.side_effect = ServiceError('vision', 'authentication')
        with self.assertRaises(ServiceError):
            list(agent.process_image(b'fixture', 'image/png'))
        self.assertEqual([], agent.memory.messages)

    def test_sdk_retries_are_disabled_and_http_statuses_classified(self):
        from core.service_errors import service_error
        with mock.patch.object(config, 'LLM_API_KEY', 'fixture'), mock.patch('core.llm_service.OpenAI') as factory:
            LLMService()
            self.assertEqual(0, factory.call_args.kwargs['max_retries'])
        with mock.patch.object(config, 'VISION_MODEL_API_KEY', 'fixture'), mock.patch('core.vision_service.OpenAI') as factory:
            VisionService()
            self.assertEqual(0, factory.call_args.kwargs['max_retries'])
        for status, kind, retryable in ((400, 'bad_request', False), (401, 'authentication', False),
                (403, 'authentication', False), (408, 'timeout', True), (429, 'rate_limited', True), (503, 'unavailable', True)):
            request = httpx.Request('POST', 'https://fixture.invalid')
            error = service_error('llm', httpx.HTTPStatusError('private', request=request, response=httpx.Response(status, request=request)))
            self.assertEqual((kind, retryable), (error.error_type, error.retryable))

    def test_optional_vision_initialization_failure_keeps_chat_available(self):
        with (mock.patch('core.agent.VisionService', side_effect=RuntimeError('private')),
                mock.patch('core.agent.LLMService'),
                mock.patch('core.agent.RAGService', side_effect=RuntimeError('private')),
                mock.patch.object(EchoAgent, '_register_core_tools'),
                mock.patch('core.agent.MemoryManager'),
                mock.patch.object(config, 'GOVERNED_LEARNING_ENABLED', False)):
            agent = EchoAgent()
        status = agent.capability_status()
        self.assertEqual('configured', status['chat']['status'])
        self.assertEqual('initialization_failed', status['vision']['reason'])
        self.assertEqual('initialization_failed', status['knowledge']['reason'])
        self.assertNotIn('private', str(status))

    def test_tool_success_envelope_can_contain_error_text(self):
        agent = EchoAgent.__new__(EchoAgent)
        self.assertEqual((True, None), agent._tool_result_status('【窗口观察成功】软件提示 API Key error，操作失败'))
        self.assertEqual((True, None), agent._tool_result_status('【文本文件读取成功】文件内容：失败 error'))
        self.assertFalse(agent._tool_result_status('【文本文件写入失败】缺少参数')[0])

    def test_stream_start_retries_but_closes_every_created_stream(self):
        service = llm()
        stream = mock.Mock()
        stream.__iter__ = mock.Mock(return_value=iter([chunk('ok')]))
        service.client.chat.completions.create.side_effect = [TimeoutError(), stream]
        with mock.patch('time.sleep'):
            self.assertEqual(['ok'], list(service.chat_stream([])))
        self.assertEqual(2, service.client.chat.completions.create.call_count)
        stream.close.assert_called_once()

    def test_general_prompt_is_shared_and_previous_context_is_bounded(self):
        self.assertEqual(observer_prompt(None), observer_prompt({'name': 'General'}))
        system, prompt = observer_prompt({'name': 'Terraria'}, 'x' * 2000)
        self.assertIn('hp_status', system)
        self.assertEqual(1000, prompt.count('x'))

    def test_tool_failure_is_typed_and_never_plain_answer_fallback(self):
        service = llm()
        service.client.chat.completions.create.side_effect = RuntimeError('private provider body')
        agent = confirmation.ToolConfirmationTests()._agent([confirmation._CountingProtectedTool()], [])
        agent.llm = service
        events = []
        with self.assertRaises(Exception) as failure:
            agent._run_tool_loop([], event_sink=events.append)
        self.assertEqual('llm', failure.exception.service)
        self.assertNotIn('private provider body', str(failure.exception))
        self.assertEqual(1, service.client.chat.completions.create.call_count)

    def test_transient_tools_retry_at_most_three_times(self):
        service = llm()
        service.client.chat.completions.create.side_effect = [TimeoutError('private'), ConnectionError('private'), response()]
        with mock.patch('time.sleep'):
            self.assertEqual('ok', service.chat_completion_with_tools([]).content)
        self.assertEqual(3, service.client.chat.completions.create.call_count)
        service.client.chat.completions.create.reset_mock(side_effect=True)
        service.client.chat.completions.create.side_effect = TimeoutError('private')
        with mock.patch('time.sleep'), self.assertRaises(Exception) as failure:
            service.chat_completion_with_tools([])
        self.assertEqual(3, service.client.chat.completions.create.call_count)
        self.assertTrue(failure.exception.retryable)
        self.assertEqual(3, failure.exception.attempts)

    def test_authentication_does_not_retry(self):
        service = llm()
        request = httpx.Request('POST', 'https://fixture.invalid')
        error = httpx.HTTPStatusError('private credential body', request=request, response=httpx.Response(401, request=request))
        service.client.chat.completions.create.side_effect = error
        with mock.patch('time.sleep'), self.assertRaises(Exception) as failure:
            service.chat_completion_with_tools([])
        self.assertEqual('authentication', failure.exception.error_type)
        self.assertFalse(failure.exception.retryable)
        self.assertEqual(1, service.client.chat.completions.create.call_count)

    def test_partial_stream_raises_without_replay_or_error_text(self):
        service = llm()
        def stream():
            yield chunk('visible partial')
            raise TimeoutError('private secret')
        service.client.chat.completions.create.return_value = stream()
        with mock.patch.object(config, 'LLM_API_KEY', 'fixture'):
            generator = service.chat_stream([])
            self.assertEqual('visible partial', next(generator))
            with self.assertRaises(Exception) as failure:
                next(generator)
        self.assertTrue(failure.exception.partial)
        self.assertFalse(failure.exception.retryable)
        self.assertEqual(1, service.client.chat.completions.create.call_count)
        self.assertNotIn('private secret', str(failure.exception))

    def test_agent_stream_failure_does_not_commit_partial_assistant(self):
        agent = local.LocalTextToolTests()._make_agent(llm())
        agent.tools = ToolRegistry()
        def stream():
            yield 'a sufficiently long visible partial answer to pass the buffer'
            raise RuntimeError('private provider body')
        agent.llm.chat_stream = mock.Mock(side_effect=lambda *a, **k: stream())
        with self.assertRaises(Exception):
            list(agent.chat('hello', allow_behavior_memory=False))
        self.assertEqual(['user'], [item['role'] for item in agent.memory.messages])

    def test_vision_failure_is_typed_and_error_dialog_remains_content(self):
        service = VisionService.__new__(VisionService)
        service.client = mock.Mock()
        service.model = 'fixture'
        with mock.patch.object(config, 'VISION_MODEL_API_KEY', 'fixture'):
            service.client.chat.completions.create.side_effect = RuntimeError('private provider body')
            with self.assertRaises(Exception) as failure:
                service.analyze_image(b'fixture')
            self.assertEqual('vision', failure.exception.service)
            self.assertNotIn('private provider body', str(failure.exception))
        vision = mock.Mock()
        vision.analyze_image.return_value = json.dumps({'description': 'API Key error：软件提示操作失败', 'category': 'NOTICE'})
        result, _ = ObserverPipeline(vision).observe(ObservationRequest(b'fixture'), apply_change_filter=False)
        self.assertTrue(result.ok)
        self.assertIn('error', result.description)

    def test_internal_typeerror_calls_vision_once(self):
        vision = mock.Mock()
        vision.analyze_image.side_effect = TypeError('internal SDK bug')
        result, _ = ObserverPipeline(vision).observe(ObservationRequest(b'fixture'))
        self.assertFalse(result.ok)
        self.assertEqual(1, vision.analyze_image.call_count)


class ObserverTemporalTests(unittest.TestCase):
    def test_failed_or_late_frame_does_not_seed_context(self):
        vision = mock.Mock()
        state = ObserverState()
        pipeline = ObserverPipeline(vision)
        vision.analyze_image.return_value = '{"description":"success","category":"NOTICE"}'
        pipeline.observe(ObservationRequest(b'first'), state, apply_change_filter=False)
        vision.analyze_image.side_effect = TimeoutError('private')
        failed, _ = pipeline.observe(ObservationRequest(b'failure'), state, apply_change_filter=False)
        self.assertEqual('timeout', failed.error_type)
        self.assertEqual('success', state.previous_context)
        def reset_during_call(*args, **kwargs):
            state.reset_context()
            return '{"description":"obsolete","category":"SPEAK"}'
        vision.analyze_image.side_effect = reset_during_call
        late, _ = pipeline.observe(ObservationRequest(b'late'), state, apply_change_filter=False)
        self.assertTrue(late.skipped)
        self.assertIsNone(state.previous_context)
        self.assertEqual([], state.speak_history)

    def test_bad_image_or_missing_decoder_never_calls_vision(self):
        vision = mock.Mock()
        pipeline = ObserverPipeline(vision, ObserverChangeDetector())
        for data in (b'', b'bad'):
            result, _ = pipeline.observe(ObservationRequest(data))
            self.assertFalse(result.ok)
            self.assertEqual('invalid_image', result.error_type)
        with mock.patch.dict('sys.modules', {'cv2': None}):
            result, _ = pipeline.observe(ObservationRequest(png('white')))
        self.assertEqual('decoder_unavailable', result.error_type)
        vision.analyze_image.assert_not_called()

    def test_two_frames_owner_and_source_isolation(self):
        vision = mock.Mock()
        vision.analyze_image.return_value = '{"description":"first successful scene","category":"NOTICE"}'
        pipeline = ObserverPipeline(vision)
        first, second = ObserverState(), ObserverState()
        pipeline.observe(ObservationRequest(b'one', source_title='A'), first, apply_change_filter=False)
        pipeline.observe(ObservationRequest(b'two', source_title='A'), first, apply_change_filter=False)
        self.assertEqual('first successful scene', vision.analyze_image.call_args.kwargs['previous_context'])
        pipeline.observe(ObservationRequest(b'new owner', source_title='A'), second, apply_change_filter=False)
        self.assertIsNone(vision.analyze_image.call_args.kwargs['previous_context'])
        pipeline.observe(ObservationRequest(b'new source', source_title='B'), first, apply_change_filter=False)
        self.assertIsNone(vision.analyze_image.call_args.kwargs['previous_context'])

    def test_real_small_images_filter_and_bad_decode(self):
        detector = ObserverChangeDetector()
        black = png('black')
        self.assertFalse(detector.should_trigger(black, 100))
        self.assertFalse(detector.should_trigger(black, 101))
        self.assertFalse(detector.should_trigger(png('black', ('white', (0, 0, 1, 1))), 102))
        self.assertTrue(detector.should_trigger(png('white'), 103))
        with self.assertRaises(Exception) as failure:
            detector.should_trigger(b'corrupt image', 104)
        self.assertEqual('invalid_image', failure.exception.error_type)


class TTSFailureTests(unittest.IsolatedAsyncioTestCase):
    async def test_tts_failure_is_visible_bounded_and_never_switches_provider(self):
        with mock.patch.object(config, 'TTS_PROVIDER', 'gpt-sovits'):
            service = TTSService()
        with mock.patch.object(service, '_generate_audio_gpt_sovits_with_retry', new_callable=mock.AsyncMock) as primary, \
                mock.patch.object(service, '_generate_audio_edge_with_retry', new_callable=mock.AsyncMock) as other, \
                mock.patch('core.tts_service.asyncio.sleep', new_callable=mock.AsyncMock):
            primary.side_effect = TimeoutError('private')
            with self.assertRaises(ServiceError) as failure:
                await service.text_to_speech('fixture')
            self.assertEqual(3, primary.await_count)
            other.assert_not_awaited()
            self.assertEqual('timeout', service.last_error)
            self.assertEqual(3, failure.exception.attempts)
            primary.reset_mock()
            primary.side_effect = ServiceError('tts', 'authentication')
            with self.assertRaises(ServiceError):
                await service.text_to_speech('fixture')
            self.assertEqual(1, primary.await_count)


if __name__ == '__main__':
    unittest.main()
