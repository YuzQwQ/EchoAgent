import copy
import inspect
import unittest
from unittest import mock

from config import config
from core.agent import EchoAgent
from core.tools.base import BaseTool, RuntimeMode, ToolRegistry
from core.tools.system_tools import GetCurrentTimeTool
import test_demand_driven_retrieval as discovery


class RegistrationIntegrityTests(unittest.TestCase):
    def test_duplicate_rejected_and_explicit_replace_preserves_order(self):
        registry = ToolRegistry()
        first = discovery._DemoTool('first')
        second = discovery._DemoTool('second')
        replacement = discovery._DemoTool('first')
        registry.register(first)
        registry.register(second)
        with self.assertRaises(ValueError):
            registry.register(replacement)
        self.assertIs(first, registry.get_tool('first'))
        registry.register(replacement, replace=True)
        self.assertEqual([replacement, second], registry.get_all_tools())

    def test_missing_schema_is_rejected_before_model_exposure(self):
        class MissingSchema(discovery._DemoTool):
            to_dict = BaseTool.to_dict
        registry = ToolRegistry()
        with self.assertRaises((ValueError, NotImplementedError)):
            registry.register(MissingSchema())
        self.assertEqual([], registry.get_all_tools())

    def test_invalid_replacement_never_destroys_existing_tool(self):
        registry = ToolRegistry()
        original = discovery._DemoTool()
        registry.register(original)
        invalid = discovery._DemoTool()
        invalid.to_dict = lambda: {'type': 'function', 'function': {'name': 'different'}}
        with self.assertRaises(ValueError):
            registry.register(invalid, replace=True)
        self.assertIs(original, registry.get_tool(original.name))

    def test_schema_name_required_and_signature_mismatches_fail(self):
        for failure in ('name', 'required', 'properties', 'hidden', 'signature', 'required_signature'):
            with self.subTest(failure=failure):
                tool = discovery._DemoTool()
                schema = copy.deepcopy(tool.to_dict())
                function = schema['function']
                if failure == 'name':
                    function['name'] = 'other'
                elif failure == 'required':
                    function['parameters']['required'] = ['absent']
                elif failure == 'properties':
                    function['parameters']['properties'] = []
                elif failure == 'hidden':
                    function['parameters']['properties']['_execution_context'] = {'type': 'object'}
                elif failure == 'signature':
                    tool.execute = lambda unrelated: None
                else:
                    tool.execute = lambda value, needed: None
                tool.to_dict = lambda: schema
                with self.assertRaises(ValueError):
                    ToolRegistry().register(tool)

    def test_no_argument_tools_do_not_require_fabricated_actions_and_keep_old_calls(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent._register_core_tools()
        names = ['VisionModule', 'TTSModule', 'MemorySystem', 'SystemSelfAwareness',
                 'ProjectHistory', 'GetCurrentTime']
        for name in names:
            with self.subTest(tool=name):
                params = agent.tools.get_tool(name).to_dict()['function']['parameters']
                self.assertEqual({}, params['properties'])
                self.assertEqual([], params.get('required', []))
        self.assertIsNone(agent.tools.get_tool('get_current_time'))
        self.assertIsInstance(GetCurrentTimeTool().execute(action='legacy', content='ignored'), str)

    def test_schema_inventory_across_modes_and_optional_capabilities(self):
        found = set()
        for mode in RuntimeMode:
            with self.subTest(mode=mode), mock.patch.multiple(config,
                    GOVERNED_LEARNING_ENABLED=True, VISUAL_SKILL_LEARNING_ENABLED=True,
                    VISUAL_CONTROL_SINGLE_STEP_ENABLED=True, VISUAL_CONTROL_CONTINUOUS_ENABLED=True,
                    VISUAL_CONTROL_KILL_SWITCH=False), mock.patch(
                    'core.desktop_control.session.VisualWindowControlManager.from_single_step_service',
                    return_value=mock.Mock()):
                agent = EchoAgent.__new__(EchoAgent)
                agent.runtime_mode = mode
                agent.tools = ToolRegistry()
                agent.visual_window_control = mock.Mock()
                agent.visual_control_manager = None
                agent.tool_policy = mock.Mock()
                agent._register_core_tools()
                for tool in agent.tools.get_all_tools():
                    found.add(tool.name)
                    self.assertIn(mode, tool.metadata.allowed_modes)
                    self.assertIsNot(type(tool).to_dict, BaseTool.to_dict)
                    schema = tool.to_dict()['function']
                    self.assertEqual(tool.name, schema['name'])
                    props = schema['parameters']['properties']
                    self.assertTrue(set(schema['parameters'].get('required', [])).issubset(props))
                    signature = inspect.signature(tool.execute)
                    if not any(p.kind == p.VAR_KEYWORD for p in signature.parameters.values()):
                        self.assertTrue(set(props).issubset(signature.parameters))
        self.assertTrue({'record_visual_feedback', 'propose_visual_skill_candidate',
                         'start_visual_control_session', 'execute_window_action'}.issubset(found))
