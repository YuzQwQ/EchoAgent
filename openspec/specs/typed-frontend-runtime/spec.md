# typed-frontend-runtime Specification

## Purpose
Define typed protocol handling, shared runtime stores, bounded diagnostics and compatible model and tool response handling across desktop surfaces.
## Requirements
### Requirement: Agent protocol handling is typed and centralized
The Renderer SHALL parse all WebSocket payloads through one AgentClient with explicit TypeScript event types. UI components and stores MUST NOT parse raw socket messages or hold separate WebSocket connections.

#### Scenario: Receive a known event
- **WHEN** AgentClient receives `chunk`, `done`, `user_input`, `trace_event`, audio or error payloads
- **THEN** it emits the corresponding typed event to the owning store or service

#### Scenario: Receive an unknown or malformed event
- **WHEN** a payload cannot be validated as a supported event
- **THEN** the client records a bounded diagnostic and ignores or reports it without crashing the UI

### Requirement: Runtime state has explicit ownership
Session, Trace, runtime and settings state SHALL have separate stores with documented actions. Stores MUST NOT query or mutate DOM elements, and components MUST use store actions or service APIs rather than mutate unrelated state directly.

#### Scenario: Connection state changes
- **WHEN** AgentClient connects, reconnects or disconnects
- **THEN** RuntimeStore updates once and all visible connection indicators derive from that state

#### Scenario: Display history is cleared
- **WHEN** the user clears frontend conversation history
- **THEN** SessionStore clears only its runtime display collection and does not call backend memory clearing unless a separate explicit command exists

### Requirement: Electron capabilities use a restricted bridge
Renderer code SHALL access desktop capabilities only through a typed `window.echoDesktop` API exposed by preload. Production windows MUST use context isolation and MUST NOT expose unrestricted Electron or Node APIs to Vue components.

#### Scenario: Select a workspace directory
- **WHEN** Settings requests directory selection
- **THEN** it invokes the bridge method and receives only the selected path or cancellation result

#### Scenario: Subscribe to an Electron event
- **WHEN** a component subscribes to a bridge event
- **THEN** the API returns an unsubscribe function and unmounting the component can remove the listener

#### Scenario: Renderer attempts direct Node access
- **WHEN** application UI code runs in the production Renderer
- **THEN** `require('electron')` and unrestricted Node integration are unavailable

### Requirement: Sensitive and large runtime data remain bounded
Trace, settings and diagnostics SHALL avoid exposing credentials and unbounded payloads. Tokens, API keys and authorization values MUST be redacted; long text MUST use bounded previews; image, audio and base64 data MUST report metadata instead of raw content.

#### Scenario: Trace contains a credential-like field
- **WHEN** a diagnostic payload includes token, api_key or authorization data
- **THEN** the rendered and copied value is redacted

#### Scenario: Trace contains binary or long content
- **WHEN** an event contains image, audio, base64 or text beyond the preview limit
- **THEN** the UI shows type/size or a truncated preview rather than the full payload

### Requirement: Frontend migration preserves backend contracts
The new frontend SHALL remain compatible with the current chat and Trace WebSocket protocol and MUST NOT change Agent Core, tool-call interpretation, tool executors or backend natural-language trigger rules as part of this change.

#### Scenario: Existing text tool is invoked through chat
- **WHEN** the model uses an existing canonical text tool while the new frontend is active
- **THEN** the backend executes the same tool loop and the user receives the same natural-language result semantics

#### Scenario: Model returns no tool call
- **WHEN** the model returns ordinary assistant content
- **THEN** the frontend displays that content and does not attempt to infer or trigger a tool

