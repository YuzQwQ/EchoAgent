import json
import os
import shutil
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from core.agent import EchoAgent
from core.tools.base import ToolRegistry
from core.tools.vault_tools import ReadVaultPageTool, SearchVaultTool
from core.vault import (
    VaultAccessDeniedError,
    VaultAdapter,
    VaultConfig,
    VaultPathError,
    VaultSectionError,
)
from core.vault.config import load_vault_config


class VaultAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = Path(tempfile.mkdtemp())
        self.root = self.temp_dir / "vault"
        self.root.mkdir()
        self._write("index.md", "# Vault 首页\n\n当前状态。")
        self._write("wiki/hot.md", "# 当前重点\n\nEcho Vault MVP。")
        self._write(
            "wiki/408/计算机网络/第5章-传输层.md",
            "# 第5章 传输层\n\n### TCP 连接建立（三次握手）\n\nTCP 通过三次握手建立可靠连接。",
        )
        self._write(
            "wiki/408/计算机组成原理/第2章 数据表示.md",
            "---\ntitle: 数据的表示和运算\n---\n\n## 补码\n\n补码让减法可以转换为加法。",
        )
        self._write(
            "wiki/项目 笔记/中文 页面.md",
            "# 中文页面\n\n含空格的路径可以读取，而且超过限制时必须明确报告截断状态和原始字符数。",
        )
        self._write(
            "wiki/章节测试.md",
            "# 章节测试\n\n"
            "## 重复标题\n第一段内容\n### 子标题\n子标题内容\n"
            "## 其他章节\n不应包含\n"
            "## 重复标题\n第二段唯一标记\n"
            "## 长章节\n" + ("很长的内容" * 20) + "\n## 结束章节\n结束。",
        )
        self._write("wiki/前言.md", "前言唯一标记\n\n## 后续标题\n后续内容。")
        self._write("diary/private.md", "# 私人日记\n\n不得读取。")
        self._write(".raw/private.md", "# 原始材料\n\n不得读取。")
        self._write("wiki/not-markdown.txt", "not markdown")
        self.config = VaultConfig(
            root=self.root,
            context_files=("wiki/hot.md", "index.md"),
            readable_dirs=("wiki", "plans", "reviews", "ideas"),
            readable_files=("index.md",),
            denied=(".raw", ".agent", ".agents", ".agent_runs", ".git", ".obsidian", "diary", "ChatSlices"),
            max_results=3,
            max_page_chars=30,
        )
        self.adapter = VaultAdapter(self.config)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _write(self, relative: str, content: str) -> Path:
        target = self.root / Path(*relative.split("/"))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return target

    def test_search_chinese_phrase_returns_ranked_source_and_snippet(self):
        results = self.adapter.search("TCP 三次握手", scopes=["wiki/408"], limit=5)
        self.assertEqual(1, len(results))
        self.assertEqual("wiki/408/计算机网络/第5章-传输层.md", results[0]["path"])
        self.assertIn("三次握手", results[0]["heading"])
        self.assertIn("三次握手", results[0]["snippet"])
        self.assertIsInstance(results[0]["score"], int)
        self.assertGreaterEqual(results[0]["match_line"], results[0]["line_start"])
        self.assertGreater(results[0]["heading_level"], 0)
        self.assertTrue(results[0]["requires_read"])

    def test_search_concept_and_empty_result(self):
        results = self.adapter.search("补码", limit=99)
        self.assertEqual("数据的表示和运算", results[0]["title"])
        self.assertIn("计算机组成原理", results[0]["path"])
        self.assertLessEqual(len(results), self.config.max_results)
        self.assertEqual([], self.adapter.search("完全不存在的查询词xyz", limit=3))

    def test_get_context_reads_only_configured_documents(self):
        context = self.adapter.get_context()
        self.assertEqual(["wiki/hot.md", "index.md"], [item["path"] for item in context["documents"]])
        self.assertNotIn("私人日记", json.dumps(context, ensure_ascii=False))

    def test_read_page_supports_chinese_spaces_and_reports_truncation(self):
        page = self.adapter.read_page("wiki/项目 笔记/中文 页面.md")
        self.assertEqual("中文页面", page["title"])
        self.assertEqual("wiki/项目 笔记/中文 页面.md", page["path"])
        self.assertTrue(page["truncated"])
        self.assertEqual(self.config.max_page_chars, len(page["content"]))
        self.assertGreater(page["total_chars"], len(page["content"]))
        self.assertIn("T", page["modified_at"])
        self.assertEqual("page", page["selection"])
        self.assertEqual("", page["heading"])

    def test_section_read_includes_child_headings_and_stops_at_peer(self):
        adapter = VaultAdapter(VaultConfig(**{**self.config.__dict__, "max_page_chars": 1000}))
        page = adapter.read_page("wiki/章节测试.md", heading="重复标题", line_start=3)
        self.assertEqual("section", page["selection"])
        self.assertEqual(2, page["heading_level"])
        self.assertEqual(3, page["line_start"])
        self.assertIn("第一段内容", page["content"])
        self.assertIn("### 子标题", page["content"])
        self.assertNotIn("## 其他章节", page["content"])
        self.assertFalse(page["truncated"])

    def test_duplicate_heading_is_disambiguated_by_search_line(self):
        adapter = VaultAdapter(VaultConfig(**{**self.config.__dict__, "max_page_chars": 1000}))
        result = adapter.search("第二段唯一标记", scopes=["wiki"], limit=1)[0]
        self.assertEqual("重复标题", result["heading"])
        page = adapter.read_page(result["path"], heading=result["heading"], line_start=result["line_start"])
        self.assertIn("第二段唯一标记", page["content"])
        self.assertNotIn("第一段内容", page["content"])
        self.assertLessEqual(page["line_start"], result["match_line"])
        self.assertLessEqual(result["match_line"], page["line_end"])

    def test_invalid_section_location_and_heading_mismatch_are_rejected(self):
        with self.assertRaises(VaultSectionError):
            self.adapter.read_page("wiki/章节测试.md", heading="不存在的标题")
        with self.assertRaises(VaultSectionError):
            self.adapter.read_page("wiki/章节测试.md", line_start=4)
        with self.assertRaises(VaultSectionError):
            self.adapter.read_page("wiki/章节测试.md", heading="其他章节", line_start=3)
        tool_error = json.loads(
            ReadVaultPageTool(lambda: self.adapter).execute(
                path="wiki/章节测试.md",
                heading="其他章节",
                line_start=3,
            )
        )
        self.assertFalse(tool_error["ok"])
        self.assertEqual("invalid_section", tool_error["error_type"])

    def test_long_section_reports_section_level_truncation(self):
        result = self.adapter.search("很长的内容", scopes=["wiki"], limit=1)[0]
        page = self.adapter.read_page(result["path"], heading=result["heading"], line_start=result["line_start"])
        self.assertEqual("长章节", page["heading"])
        self.assertEqual("section", page["selection"])
        self.assertTrue(page["truncated"])
        self.assertEqual(self.config.max_page_chars, len(page["content"]))
        self.assertGreater(page["total_chars"], len(page["content"]))

    def test_match_before_first_heading_uses_match_line_as_start(self):
        result = self.adapter.search("前言唯一标记", scopes=["wiki"], limit=1)[0]
        self.assertEqual("", result["heading"])
        self.assertEqual(0, result["heading_level"])
        self.assertEqual(result["match_line"], result["line_start"])

    def test_rejects_traversal_absolute_non_markdown_and_private_paths(self):
        cases = (
            ("../../outside.md", VaultPathError),
            (str((self.root / "index.md").resolve()), VaultPathError),
            ("wiki/not-markdown.txt", VaultPathError),
            ("diary/private.md", VaultAccessDeniedError),
            (".raw/private.md", VaultAccessDeniedError),
            ("README.md", VaultAccessDeniedError),
        )
        for path, error_type in cases:
            with self.subTest(path=path):
                with self.assertRaises(error_type):
                    self.adapter.read_page(path)

    def test_invalid_scope_cannot_expand_authorization(self):
        for scopes in (["diary"], ["../../"], [str(self.root / "wiki")], "wiki"):
            with self.subTest(scopes=scopes):
                with self.assertRaises((VaultPathError, VaultAccessDeniedError)):
                    self.adapter.search("私人", scopes=scopes)

    def test_link_escape_is_rejected_when_symlinks_are_available(self):
        outside = self.temp_dir / "outside.md"
        outside.write_text("outside", encoding="utf-8")
        link = self.root / "wiki" / "outside-link.md"
        try:
            os.symlink(outside, link)
        except OSError as error:
            self.skipTest(f"symlink creation is unavailable: {error}")
        with self.assertRaises(VaultPathError):
            self.adapter.read_page("wiki/outside-link.md")

    def test_root_containment_rejects_a_resolved_outside_target(self):
        with self.assertRaises(VaultPathError):
            self.adapter._resolved_target(("..", "outside.md"))

    def test_json_config_and_root_environment_override(self):
        other_root = self.temp_dir / "other-vault"
        other_root.mkdir()
        config_path = self.temp_dir / "vault.json"
        config_path.write_text(
            json.dumps({"root": str(self.root), "readable_dirs": ["wiki"], "readable_files": ["index.md"]}),
            encoding="utf-8",
        )
        with mock.patch.dict(os.environ, {"ECHO_VAULT_ROOT": str(other_root)}):
            loaded = load_vault_config(config_path)
        self.assertEqual(other_root.resolve(), loaded.root)
        self.assertEqual(("wiki",), loaded.readable_dirs)


class VaultToolTests(unittest.TestCase):
    class FakeMemory:
        def __init__(self):
            self.messages = []
            self.turn = 0

        def add_message(self, role, content):
            self.messages.append({"role": role, "content": content})

        def increment_turn(self):
            self.turn += 1

        def get_context(self):
            return list(self.messages)

        def get_turn(self):
            return self.turn

        def get_l0(self):
            return []

        def get_l1(self):
            return []

        def get_l2(self):
            return []

        def add_l2_event(self, *args, **kwargs):
            pass

        def update_cooldown(self, *args, **kwargs):
            pass

    class SequenceLLM:
        def __init__(self, responses):
            self.responses = list(responses)
            self.messages = []

        def chat_completion_with_tools(self, messages, *args, **kwargs):
            self.messages.append(list(messages))
            return self.responses.pop(0)

    class SpyAdapter:
        def __init__(self):
            self.search_calls = []
            self.read_calls = []

        def search(self, query, scopes=None, limit=5):
            self.search_calls.append((query, scopes, limit))
            return [{
                "path": "wiki/page.md",
                "title": "Page",
                "heading": "Topic",
                "heading_level": 2,
                "line_start": 12,
                "match_line": 13,
                "snippet": "match",
                "score": 9,
                "requires_read": True,
            }]

        def read_page(self, path, heading=None, line_start=None):
            self.read_calls.append((path, heading, line_start))
            return {
                "path": path,
                "title": "Page",
                "heading": heading or "",
                "heading_level": 2 if heading else 0,
                "line_start": line_start or 1,
                "line_end": (line_start or 1) + 2,
                "selection": "section" if heading or line_start else "page",
                "content": "source content",
                "modified_at": "2026-07-11T00:00:00+00:00",
                "truncated": False,
                "total_chars": 14,
            }

    def _tool_call_response(self, name, arguments):
        function = types.SimpleNamespace(name=name, arguments=json.dumps(arguments, ensure_ascii=False))
        call = types.SimpleNamespace(id="call_1", type="function", function=function)
        return types.SimpleNamespace(content=None, tool_calls=[call])

    def _agent(self, llm, spy):
        agent = EchoAgent.__new__(EchoAgent)
        agent.llm = llm
        agent.memory = self.FakeMemory()
        agent.rag = None
        agent.l2_max_items = 50
        agent.tools = ToolRegistry()
        agent.tools.register(SearchVaultTool(lambda: spy))
        agent.tools.register(ReadVaultPageTool(lambda: spy))
        agent._run_async_summary = lambda: None
        return agent

    def test_tool_schemas_use_canonical_names_and_required_arguments(self):
        search_schema = SearchVaultTool().to_dict()["function"]
        read_schema = ReadVaultPageTool().to_dict()["function"]
        self.assertEqual("search_vault", search_schema["name"])
        self.assertEqual(["query"], search_schema["parameters"]["required"])
        self.assertEqual("read_vault_page", read_schema["name"])
        self.assertEqual(["path"], read_schema["parameters"]["required"])
        self.assertIn("heading", read_schema["parameters"]["properties"])
        self.assertIn("line_start", read_schema["parameters"]["properties"])

    def test_ordinary_text_response_does_not_access_vault(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM([types.SimpleNamespace(content="普通回复", tool_calls=[])])
        result = self._agent(llm, spy)._run_tool_calls([], "随便聊聊")
        self.assertEqual("普通回复", result["text_response"])
        self.assertEqual([], spy.search_calls)
        self.assertEqual([], spy.read_calls)

    def test_explicit_search_tool_call_returns_structured_tool_result(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM(
            [
                self._tool_call_response("search_vault", {"query": "TCP", "scopes": ["wiki/408"]}),
                types.SimpleNamespace(content="我找到了相关页面。", tool_calls=[]),
            ]
        )
        result = self._agent(llm, spy)._run_tool_calls([], "查一下 TCP")
        self.assertEqual([("TCP", ["wiki/408"], 5)], spy.search_calls)
        self.assertEqual("我找到了相关页面。", result["text_response"])
        payload = result["executed_tools"][0]["payload"]
        self.assertTrue(payload["ok"])
        self.assertEqual("search", payload["action"])
        self.assertEqual("wiki/page.md", payload["results"][0]["path"])
        self.assertTrue(payload["requires_read"])

    def test_explicit_read_tool_call_is_required_to_read_page(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM(
            [
                self._tool_call_response("read_vault_page", {"path": "wiki/page.md"}),
                types.SimpleNamespace(content="根据原文，结论如下。", tool_calls=[]),
            ]
        )
        result = self._agent(llm, spy)._run_tool_calls([], "读取候选页面")
        self.assertEqual([("wiki/page.md", None, None)], spy.read_calls)
        self.assertEqual("根据原文，结论如下。", result["text_response"])
        self.assertEqual("source content", result["executed_tools"][0]["payload"]["page"]["content"])

    def test_search_then_section_read_runs_as_two_explicit_tool_rounds(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM(
            [
                self._tool_call_response("search_vault", {"query": "topic"}),
                self._tool_call_response(
                    "read_vault_page",
                    {"path": "wiki/page.md", "heading": "Topic", "line_start": 12},
                ),
                types.SimpleNamespace(
                    content="笔记记录了 source content。\n\n来源：`wiki/page.md` > Topic",
                    tool_calls=[],
                ),
            ]
        )
        result = self._agent(llm, spy)._run_tool_calls([], "从知识库查 topic")
        self.assertEqual(2, result["tool_calls"])
        self.assertEqual([("topic", None, 5)], spy.search_calls)
        self.assertEqual([("wiki/page.md", "Topic", 12)], spy.read_calls)
        self.assertIn("来源", result["text_response"])

    def test_vault_grounding_rules_are_injected_into_model_context(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM(
            [
                self._tool_call_response("search_vault", {"query": "topic"}),
                types.SimpleNamespace(content="未读取原文，不能下结论。", tool_calls=[]),
            ]
        )
        self._agent(llm, spy)._run_tool_calls([], "查 topic")
        first_system = "\n".join(
            item.get("content", "") for item in llm.messages[0] if item.get("role") == "system"
        )
        second_system = "\n".join(
            item.get("content", "") for item in llm.messages[1] if item.get("role") == "system"
        )
        self.assertIn("搜索结果只是定位信息", first_system)
        self.assertIn("不得把 search_vault 的 snippet 冒充已读取原文", first_system)
        self.assertIn("Vault 相对路径", second_system)
        self.assertIn("通用知识补充", second_system)

    def test_missing_arguments_return_structured_error_without_access(self):
        spy = self.SpyAdapter()
        search_error = json.loads(SearchVaultTool(lambda: spy).execute())
        read_error = json.loads(ReadVaultPageTool(lambda: spy).execute())
        self.assertFalse(search_error["ok"])
        self.assertEqual("missing_argument", search_error["error_type"])
        self.assertFalse(read_error["ok"])
        self.assertEqual([], spy.search_calls)
        self.assertEqual([], spy.read_calls)

    def test_unknown_vault_alias_is_not_mapped_to_canonical_tool(self):
        spy = self.SpyAdapter()
        llm = self.SequenceLLM(
            [
                self._tool_call_response("search_knowledge", {"query": "topic"}),
                types.SimpleNamespace(content="工具名无效。", tool_calls=[]),
            ]
        )
        result = self._agent(llm, spy)._run_tool_calls([], "查 topic")
        self.assertEqual([], spy.search_calls)
        self.assertEqual("unknown_tool", result["executed_tools"][0]["payload"]["error_type"])

    def test_agent_registers_both_vault_tools(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()
        agent._register_core_tools()
        names = {tool.name for tool in agent.tools.get_all_tools()}
        self.assertIn("search_vault", names)
        self.assertIn("read_vault_page", names)

    def test_launcher_packages_vault_configuration(self):
        project_root = Path(__file__).resolve().parents[1]
        builder_config = json.loads(
            (project_root / "frontend" / "electron-builder.launcher.json").read_text(encoding="utf-8")
        )
        resources = {(item.get("from"), item.get("to")) for item in builder_config["extraResources"]}
        self.assertIn(("../config/vault.json", "backend/config/vault.json"), resources)


if __name__ == "__main__":
    unittest.main()
