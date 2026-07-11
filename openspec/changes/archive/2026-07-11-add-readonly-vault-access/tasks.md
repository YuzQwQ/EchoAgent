## 1. Vault configuration and models

- [x] 1.1 Add the standard-library Vault JSON configuration with safe defaults and environment overrides
- [x] 1.2 Add typed result models for context documents, search results, and page reads

## 2. Read-only adapter

- [x] 2.1 Implement shared path normalization, deny-first authorization, Markdown-only checks, and root containment
- [x] 2.2 Implement `get_context()` and `read_page()` with UTF-8 metadata and explicit truncation
- [x] 2.3 Implement normalized Markdown search with bounded explainable scoring, heading-aware snippets, scopes, and result limits

## 3. Echo tool integration

- [x] 3.1 Add canonical `search_vault` and `read_vault_page` schemas and JSON executors in a dedicated tool module
- [x] 3.2 Register both Vault tools in EchoAgent without changing the existing tool-call loop
- [x] 3.3 Extend Agent tool action and error metadata for Vault search/read results
- [x] 3.4 Package the Vault JSON configuration with the launcher backend

## 4. Verification

- [x] 4.1 Add adapter tests for Chinese search, empty results, source snippets, context reads, Unicode paths, and truncation
- [x] 4.2 Add security tests for traversal, absolute paths, denied directories, unsupported extensions, invalid scopes, and link escape
- [x] 4.3 Add tool and Agent tests proving only explicit canonical tool calls search or read the Vault
- [x] 4.4 Run OpenSpec validation, Python compilation, the complete unit test suite, and real-Vault smoke queries
