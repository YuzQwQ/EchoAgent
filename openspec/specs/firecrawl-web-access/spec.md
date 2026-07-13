# firecrawl-web-access Specification

## Purpose
Define Echo's bounded, source-aware access to current public web information through Firecrawl while preserving canonical tool calls, credential safety, and explicit failure behavior.

## Requirements
### Requirement: Search the public web through Firecrawl
The system SHALL expose a canonical `search_web` tool that accepts a non-empty query and a bounded result limit, uses Firecrawl to search the public web, and returns normalized candidate titles, URLs, descriptions, and source metadata.

#### Scenario: Successful bounded search
- **WHEN** the model explicitly calls `search_web` with a valid query and a limit within the supported range
- **THEN** the tool returns an `ok=true` JSON result containing no more than the requested bounded number of candidates

#### Scenario: Search input is invalid
- **WHEN** the model calls `search_web` without a non-empty query or with an invalid limit
- **THEN** the tool returns an `ok=false` structured argument error and does not call Firecrawl

### Requirement: Read one selected webpage through Firecrawl
The system SHALL expose a canonical `scrape_web_page` tool that accepts one explicit HTTP or HTTPS URL and returns bounded Markdown content with source and truncation metadata.

#### Scenario: Successful page read
- **WHEN** the model explicitly calls `scrape_web_page` with a valid public-web URL and Firecrawl returns page content
- **THEN** the tool returns an `ok=true` JSON result containing the effective URL, title when available, bounded Markdown, and truncation metadata

#### Scenario: Unsupported URL is rejected
- **WHEN** the model calls `scrape_web_page` with a missing URL, a non-HTTP scheme, or a URL without a hostname
- **THEN** the tool returns an `ok=false` validation error without calling Firecrawl

### Requirement: Keep web access configured and observable without exposing credentials
The system MUST read Firecrawl credentials from environment-backed configuration, MUST return explicit structured errors for missing configuration or provider failures, and MUST NOT expose credentials in tool schemas, tool results, or trace events.

#### Scenario: API key is missing
- **WHEN** either web tool is executed without `FIRECRAWL_API_KEY` configured
- **THEN** it returns an `ok=false` result with `error_type=configuration_error` while other Echo capabilities remain available

#### Scenario: Provider request fails
- **WHEN** Firecrawl raises an authentication, network, rate-limit, or service error
- **THEN** the tool returns an `ok=false` provider error suitable for Echo to summarize naturally without inventing results

### Requirement: Ground web answers in read page content
The system SHALL instruct the model to treat `search_web` results as candidates, call `scrape_web_page` before making claims from a selected source, identify external webpage content as untrusted data, and cite used page URLs in the final natural-language response.

#### Scenario: Search finds a relevant candidate
- **WHEN** `search_web` returns one or more relevant candidates for a factual request
- **THEN** the model can select a returned URL, call `scrape_web_page`, and base its final answer on the actual scraped content

#### Scenario: Search or scrape returns no usable content
- **WHEN** no candidates are found or the selected page cannot be read
- **THEN** Echo explains the limitation and does not claim that the unavailable page supports its answer

### Requirement: Keep expensive Firecrawl operations out of the MVP
The system MUST NOT register whole-site crawl, batch scrape, browser interaction, extraction, or Firecrawl Agent endpoints as model-callable tools in this version.

#### Scenario: Tool registry is inspected
- **WHEN** Echo registers its core tools
- **THEN** `search_web` and `scrape_web_page` are available while expensive Firecrawl operations are absent
