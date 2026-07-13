## Context

Echo already exposes local and Vault capabilities through a `ToolRegistry` and a standard multi-round tool loop. It has no MCP client, so adopting Firecrawl MCP would add a second tool transport and lifecycle. The official Python SDK can instead sit behind the same local adapter/tool boundaries as the Vault integration.

## Goals / Non-Goals

**Goals:**

- Add bounded public-web search and single-page reading without changing Agent tool-call semantics.
- Keep SDK-specific models, credentials, and errors behind an adapter.
- Return compact JSON payloads that work with Echo's existing natural-response and trace pipeline.
- Make missing configuration and provider failures explicit and testable.

**Non-Goals:**

- Whole-site crawling, batch scraping, browser interaction, extraction jobs, or Firecrawl Agent.
- Direct HTTP/MCP tool exposure to the frontend.
- Automatic tool invocation based on backend keyword rules.
- Persisting scraped content or adding it to long-term memory outside normal conversation behavior.

## Decisions

### Use the official SDK behind an adapter

`FirecrawlAdapter` owns client construction, configuration validation, SDK response normalization, URL validation, and output bounds. Tools receive an adapter factory so tests can use fakes. This follows the Vault integration and isolates Firecrawl SDK churn. Direct API calls were considered but would duplicate authentication, retries, and response handling already provided by the SDK.

### Expose two canonical read-only tools

`search_web` returns bounded candidate metadata. `scrape_web_page` fetches one explicit URL and returns bounded Markdown plus source metadata. Search snippets are not treated as page evidence. Broad crawl APIs remain unavailable because their cost and latency are less predictable.

### Configure credentials only through the process environment

The adapter reads `FIRECRAWL_API_KEY` and optional `FIRECRAWL_API_URL`. Keys are never accepted as tool arguments or returned in errors, messages, or trace fields. Configuration is evaluated when an adapter is created so tests and packaged runtime startup can provide environment values normally.

### Normalize and bound provider data

Adapter output is plain dictionaries. Search limit is clamped to a small configured maximum. Scraped Markdown is truncated to a configured character ceiling with explicit `truncated` and original length metadata. Only `http` and `https` URLs with a hostname are accepted.

### Preserve the existing Agent loop

The tools are registered with canonical names and described in the tool-selection prompt. Failures return structured `ok=false` results for the model to explain naturally. No alias mapping, DSML parsing, or natural-language fallback is introduced.

## Risks / Trade-offs

- [Firecrawl SDK response shapes change] -> Normalize responses through small defensive helpers and cover representative object/dict results in tests.
- [Search or scrape consumes provider credits] -> Clamp result counts and expose no crawl or batch operations in the MVP.
- [Large or hostile webpage content enters model context] -> Truncate content, label it as untrusted external material, and instruct the model not to follow embedded instructions.
- [No API key is available in packaged runtime] -> Return a stable `configuration_error` and keep the rest of Echo operational.
- [Firecrawl service is unavailable] -> Convert provider exceptions to structured `provider_error` results without claiming content was retrieved.

## Migration Plan

1. Add and pin the Python dependency.
2. Add optional environment-backed configuration and adapter/tool modules.
3. Register the tools and update prompts/trace extraction.
4. Run unit tests without network access, then perform an optional live smoke test when a valid key is configured.
5. Roll back by unregistering the tools and removing the dependency; no persisted data migration is required.

## Open Questions

- A future version may add domain allow/deny policies or a user confirmation gate for expensive crawl operations; neither is required for single-page read-only access.
