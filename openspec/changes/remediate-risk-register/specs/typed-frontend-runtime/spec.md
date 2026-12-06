## ADDED Requirements

### Requirement: WebSocket authentication protects long-lived credentials
When credentials are configured, the client SHALL obtain a bounded short-lived ticket over authenticated HTTP before opening a WebSocket. Long-lived access and admin credentials MUST NOT appear in WebSocket URLs. Ticket failures SHALL produce a credential-free diagnostic and bounded-rate retry; unauthenticated local operation SHALL remain supported.

#### Scenario: Ticket succeeds
- **WHEN** the configured authenticated ticket endpoint returns a valid ticket
- **THEN** the client opens a WebSocket with only the ticket query parameter and sends long-lived credentials only in HTTP authentication headers

#### Scenario: Ticket fails or is malformed
- **WHEN** ticket retrieval fails, times out, returns non-success status, or supplies an invalid ticket
- **THEN** no WebSocket is opened, the disconnected state and readable diagnostic are emitted, and a later retry never falls back to access_token or admin_token URL parameters

#### Scenario: Disconnect while a ticket request is pending
- **WHEN** the user disconnects or a newer connection attempt supersedes a pending ticket request
- **THEN** the pending request is cancelled and a late response cannot open a socket or schedule a stale retry

#### Scenario: Credentials are absent
- **WHEN** the client has no access or admin credential
- **THEN** it can attempt the existing unauthenticated connection without ticket or credential query parameters and server authorization remains authoritative

## MODIFIED Requirements

### Requirement: Sensitive and large runtime data remain bounded
Trace, settings and diagnostics SHALL avoid exposing credentials and unbounded payloads. Tokens, API keys and authorization values MUST be redacted from fields and free text before truncation, storage, rendering, copying or forwarding; long text MUST use bounded previews; image, audio and base64 data MUST report metadata instead of raw content. Trace traversal MUST have depth, entry and text limits.

#### Scenario: Trace contains a credential-like field
- **WHEN** a diagnostic payload includes token, api_key or authorization data
- **THEN** the rendered and copied value is redacted

#### Scenario: Trace contains binary or long content
- **WHEN** an event contains image, audio, base64 or text beyond the preview limit
- **THEN** the UI shows type/size or a truncated preview rather than the full payload

#### Scenario: Free text contains a credential
- **WHEN** a message contains current client credentials, credential URL parameters, Bearer authorization, or recognizable key forms
- **THEN** stored, displayed, copied and detached-window values contain redacted text, including when a credential crosses the preview boundary

#### Scenario: Trace contains deeply nested or cyclic content
- **WHEN** a payload exceeds diagnostic traversal limits or references itself
- **THEN** the client stores a bounded omission marker without throwing or rendering an unbounded structure
