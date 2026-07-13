import json
import unittest
from types import SimpleNamespace

from core.agent import EchoAgent
from core.tools.base import ToolRegistry
from core.tools.web_tools import ScrapeWebPageTool, SearchWebTool
from core.web import (
    FirecrawlAdapter,
    FirecrawlConfigurationError,
    FirecrawlContentError,
    FirecrawlProviderError,
    FirecrawlValidationError,
)


class FakeFirecrawlClient:
    def __init__(self, *, search_response=None, scrape_response=None, error=None):
        self.search_response = search_response
        self.scrape_response = scrape_response
        self.error = error
        self.search_calls = []
        self.scrape_calls = []

    def search(self, query, **kwargs):
        self.search_calls.append((query, kwargs))
        if self.error:
            raise self.error
        return self.search_response

    def scrape(self, url, **kwargs):
        self.scrape_calls.append((url, kwargs))
        if self.error:
            raise self.error
        return self.scrape_response


def adapter_for(client, **kwargs):
    return FirecrawlAdapter(
        api_key="fc-test-secret",
        api_url="https://api.firecrawl.dev",
        client_factory=lambda **client_kwargs: client,
        **kwargs,
    )


class FirecrawlAdapterTests(unittest.TestCase):
    def test_search_normalizes_object_and_dict_results_and_clamps_limit(self):
        response = SimpleNamespace(
            web=[
                SimpleNamespace(
                    title="First result",
                    url="https://example.com/one",
                    description="First description",
                ),
                {
                    "title": "Second result",
                    "url": "https://example.com/two",
                    "description": "Second description",
                },
                {"title": "Ignored because it has no URL"},
            ]
        )
        client = FakeFirecrawlClient(search_response=response)

        result = adapter_for(client, max_results=2).search("Echo Firecrawl", limit=20)

        self.assertEqual(2, result["effective_limit"])
        self.assertEqual(2, result["count"])
        self.assertEqual("https://example.com/one", result["results"][0]["url"])
        self.assertEqual("Second result", result["results"][1]["title"])
        self.assertEqual(
            ("Echo Firecrawl", {"sources": ["web"], "limit": 2}),
            client.search_calls[0],
        )

    def test_scrape_returns_bounded_markdown_and_source_metadata(self):
        document = SimpleNamespace(
            markdown="abcdefghij",
            metadata=SimpleNamespace(
                model_dump=lambda **kwargs: {
                    "title": "Example",
                    "source_url": "https://example.com/canonical",
                    "description": "A page",
                }
            ),
        )
        client = FakeFirecrawlClient(scrape_response=document)

        result = adapter_for(client, max_page_chars=6).scrape("https://example.com/page#part")

        self.assertEqual("abcdef", result["markdown"])
        self.assertEqual(6, result["char_count"])
        self.assertEqual(10, result["original_char_count"])
        self.assertTrue(result["truncated"])
        self.assertEqual("https://example.com/canonical", result["url"])
        called_url, options = client.scrape_calls[0]
        self.assertEqual("https://example.com/page", called_url)
        self.assertEqual(["markdown"], options["formats"])
        self.assertTrue(options["only_main_content"])
        self.assertTrue(options["remove_base64_images"])

    def test_scrape_rejects_non_public_urls_before_provider_call(self):
        invalid_urls = [
            "ftp://example.com/file",
            "http://localhost:8080",
            "http://127.0.0.1/private",
            "http://10.0.0.1/private",
            "https://user:pass@example.com/private",
            "not-a-url",
        ]
        client = FakeFirecrawlClient(scrape_response={"markdown": "unused"})
        adapter = adapter_for(client)

        for url in invalid_urls:
            with self.subTest(url=url):
                with self.assertRaises(FirecrawlValidationError):
                    adapter.scrape(url)
        self.assertEqual([], client.scrape_calls)

    def test_missing_api_key_returns_configuration_error_without_client_creation(self):
        created = []
        adapter = FirecrawlAdapter(
            api_key="",
            client_factory=lambda **kwargs: created.append(kwargs),
        )

        with self.assertRaises(FirecrawlConfigurationError):
            adapter.search("test")
        self.assertEqual([], created)

    def test_provider_error_redacts_credentials(self):
        client = FakeFirecrawlClient(
            error=RuntimeError("Authorization: Bearer fc-test-secret api_key=fc-other-secret")
        )

        with self.assertRaises(FirecrawlProviderError) as caught:
            adapter_for(client).search("test")

        message = str(caught.exception)
        self.assertNotIn("fc-test-secret", message)
        self.assertNotIn("fc-other-secret", message)
        self.assertIn("[redacted]", message)

    def test_empty_scrape_content_is_explicit_error(self):
        client = FakeFirecrawlClient(scrape_response={"markdown": "", "metadata": {}})

        with self.assertRaises(FirecrawlContentError):
            adapter_for(client).scrape("https://example.com")

    def test_invalid_search_arguments_do_not_call_provider(self):
        client = FakeFirecrawlClient(search_response=SimpleNamespace(web=[]))
        adapter = adapter_for(client)

        for query, limit in [("", 5), ("valid", 0), ("valid", True), ("valid", "5")]:
            with self.subTest(query=query, limit=limit):
                with self.assertRaises(FirecrawlValidationError):
                    adapter.search(query, limit=limit)
        self.assertEqual([], client.search_calls)


class FirecrawlToolTests(unittest.TestCase):
    class SequenceLLM:
        def __init__(self, responses):
            self.responses = list(responses)
            self.messages = []

        def chat_completion_with_tools(self, messages, *args, **kwargs):
            self.messages.append(list(messages))
            return self.responses.pop(0)

    @staticmethod
    def _tool_response(name, arguments, call_id="call_web_1"):
        function = SimpleNamespace(name=name, arguments=json.dumps(arguments))
        tool_call = SimpleNamespace(id=call_id, type="function", function=function)
        return SimpleNamespace(content=None, tool_calls=[tool_call])

    def test_search_tool_returns_structured_candidates(self):
        client = FakeFirecrawlClient(
            search_response=SimpleNamespace(
                web=[
                    SimpleNamespace(
                        title="Docs",
                        url="https://example.com/docs",
                        description="Documentation",
                    )
                ]
            )
        )
        tool = SearchWebTool(lambda: adapter_for(client))

        payload = json.loads(tool.execute(query="Echo docs", limit=3))

        self.assertTrue(payload["ok"])
        self.assertEqual("search_web", payload["tool"])
        self.assertEqual("search", payload["action"])
        self.assertEqual("candidates", payload["result_kind"])
        self.assertTrue(payload["requires_scrape"])
        self.assertIn("https://example.com/docs", payload["content_preview"])

    def test_scrape_tool_returns_structured_page(self):
        client = FakeFirecrawlClient(
            scrape_response={
                "markdown": "# Documentation\n\nGrounded content.",
                "metadata": {"title": "Docs", "source_url": "https://example.com/docs"},
            }
        )
        tool = ScrapeWebPageTool(lambda: adapter_for(client))

        payload = json.loads(tool.execute(url="https://example.com/docs"))

        self.assertTrue(payload["ok"])
        self.assertEqual("scrape_web_page", payload["tool"])
        self.assertEqual("scrape", payload["action"])
        self.assertEqual("https://example.com/docs", payload["url"])
        self.assertIn("Grounded content", payload["page"]["markdown"])

    def test_tools_return_structured_errors(self):
        search_missing = json.loads(SearchWebTool().execute(query=""))
        scrape_invalid = json.loads(
            ScrapeWebPageTool(lambda: FirecrawlAdapter(api_key="fc-test-secret")).execute(
                url="file:///etc/passwd"
            )
        )
        missing_config = json.loads(
            SearchWebTool(lambda: FirecrawlAdapter(api_key="")).execute(query="test")
        )

        self.assertEqual("missing_argument", search_missing["error_type"])
        self.assertEqual("invalid_argument", scrape_invalid["error_type"])
        self.assertEqual("configuration_error", missing_config["error_type"])
        self.assertFalse(search_missing["ok"])
        self.assertFalse(scrape_invalid["ok"])
        self.assertFalse(missing_config["ok"])

    def test_tool_schemas_use_only_canonical_names_and_bounded_inputs(self):
        search_schema = SearchWebTool().to_dict()["function"]
        scrape_schema = ScrapeWebPageTool().to_dict()["function"]

        self.assertEqual("search_web", search_schema["name"])
        self.assertEqual(["query"], search_schema["parameters"]["required"])
        self.assertEqual(8, search_schema["parameters"]["properties"]["limit"]["maximum"])
        self.assertEqual("scrape_web_page", scrape_schema["name"])
        self.assertEqual(["url"], scrape_schema["parameters"]["required"])

    def test_core_registry_exposes_only_bounded_firecrawl_tools(self):
        agent = EchoAgent.__new__(EchoAgent)
        agent.tools = ToolRegistry()

        agent._register_core_tools()

        names = {tool.name for tool in agent.tools.get_all_tools()}
        self.assertIn("search_web", names)
        self.assertIn("scrape_web_page", names)
        self.assertNotIn("crawl_website", names)
        self.assertNotIn("batch_scrape", names)
        self.assertNotIn("firecrawl_agent", names)
        self.assertEqual("search", agent._tool_action("search_web"))
        self.assertEqual("scrape", agent._tool_action("scrape_web_page"))
        self.assertIn("不得把 search_web 的摘要冒充已读取网页", agent._build_tool_selection_prompt())
        self.assertIn("必须列出实际读取页面的 URL", agent._build_post_tool_response_prompt())

    def test_standard_tool_loop_returns_natural_reply_and_bounded_trace(self):
        client = FakeFirecrawlClient(
            scrape_response={
                "markdown": "x" * 800,
                "metadata": {"title": "Docs", "source_url": "https://example.com/docs"},
            }
        )
        llm = self.SequenceLLM(
            [
                self._tool_response("scrape_web_page", {"url": "https://example.com/docs"}),
                SimpleNamespace(content="我读完页面了，并会附上来源。", tool_calls=[]),
            ]
        )
        agent = EchoAgent.__new__(EchoAgent)
        agent.llm = llm
        agent.tools = ToolRegistry()
        agent.tools.register(ScrapeWebPageTool(lambda: adapter_for(client, max_page_chars=800)))
        events = []

        result = agent._run_tool_loop(
            [{"role": "user", "content": "读取这个网页"}],
            event_sink=events.append,
            trace_id="webtrace",
        )

        self.assertEqual("我读完页面了，并会附上来源。", result["text_response"])
        self.assertEqual(1, result["tool_calls"])
        final_roles = [message["role"] for message in llm.messages[-1]]
        self.assertIn("assistant", final_roles)
        self.assertIn("tool", final_roles)
        tool_result = next(event for event in events if event["event"] == "tool_result")
        self.assertTrue(tool_result["ok"])
        self.assertEqual("scrape_web_page", tool_result["tool"])
        self.assertLessEqual(len(tool_result["page"]["markdown"]), 514)
        self.assertTrue(tool_result["page"]["markdown"].endswith("...[truncated]"))


if __name__ == "__main__":
    unittest.main()
