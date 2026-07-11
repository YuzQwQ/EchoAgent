## 1. Search location metadata

- [x] 1.1 Extend Vault search result and page models with heading level, section line range, match line, and selection metadata
- [x] 1.2 Update search scoring output to preserve the best heading location and snippet source line

## 2. Section-level reading

- [x] 2.1 Implement heading lookup by normalized text and exact 1-based line_start validation
- [x] 2.2 Implement Markdown heading-level section boundaries with child heading inclusion
- [x] 2.3 Preserve whole-page compatibility and apply explicit truncation metadata to selected sections
- [x] 2.4 Accept authorized single-directory search scopes without widening private-directory access

## 3. Tool and response grounding

- [x] 3.1 Add heading and line_start to read_vault_page schema and structured tool results
- [x] 3.2 Mark search results as candidates requiring page reads and strengthen both Vault tool descriptions
- [x] 3.3 Add Vault-specific search-before-read, source citation, inference boundary, truncation, and failure rules to Agent prompts

## 4. Verification and packaging

- [x] 4.1 Add adapter tests for section boundaries, child headings, duplicate headings, invalid locations, and long sections
- [x] 4.2 Add Agent tests for search-to-read multi-round calls, canonical-only execution, and grounding prompt injection
- [x] 4.3 Run strict OpenSpec validation, Python compilation, and the complete unit test suite
- [x] 4.4 Rebuild launcher and verify packaged schemas plus real-Vault section retrieval
