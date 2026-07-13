## 1. Dependency And Configuration

- [x] 1.1 Add the pinned official Firecrawl Python SDK dependency.
- [x] 1.2 Add environment-backed Firecrawl API URL, key, and bounded output settings.

## 2. Web Access Implementation

- [x] 2.1 Implement a read-only Firecrawl adapter with defensive SDK normalization, URL validation, and output limits.
- [x] 2.2 Implement canonical `search_web` and `scrape_web_page` tools with structured success and error payloads.
- [x] 2.3 Register the tools and extend Agent selection, post-tool grounding, action, preview, and trace behavior.

## 3. Verification

- [x] 3.1 Add unit tests for successful search/scrape, validation, truncation, missing configuration, provider errors, schemas, and registry scope.
- [x] 3.2 Run Python compilation, the full unittest suite, and strict OpenSpec validation.
