## Why

Echo currently has no reliable way to search the public web or ground an answer in the contents of a specific webpage. Adding a small Firecrawl-backed capability gives the agent current external information while preserving the existing canonical tool-call flow and observable safety boundaries.

## What Changes

- Add a read-only Firecrawl adapter configured exclusively through environment variables.
- Add canonical `search_web` and `scrape_web_page` tools to the existing tool registry.
- Require search results to be treated as candidates and relevant pages to be scraped before making source-grounded claims.
- Limit result counts and returned page content, validate URLs, and return structured errors without exposing credentials.
- Add tool-loop guidance, trace metadata support, dependency declaration, and focused unit tests.
- Do not expose crawl, batch scrape, extraction, browser interaction, or Firecrawl Agent endpoints in this version.

## Capabilities

### New Capabilities

- `firecrawl-web-access`: Search the public web and read a selected webpage through bounded, source-aware Firecrawl tools.

### Modified Capabilities

None.

## Impact

- Adds the official `firecrawl-py` backend dependency and optional `FIRECRAWL_API_KEY` / `FIRECRAWL_API_URL` configuration.
- Adds a backend adapter and tool module, registers two new tools in `EchoAgent`, and extends tool prompts and structured trace extraction.
- Does not change the frontend protocol, Agent tool-call mechanism, local file safety rules, or existing tools.
