## ADDED Requirements

### Requirement: Provider failures remain separate from model content
Model and vision services SHALL raise typed failures with bounded public service, error type, retryability and partial-output fields. Agent and transport SHALL propagate failures without converting them into ordinary assistant text, successful completion, visual descriptions or stored assistant memories. Descriptions of errors on screen SHALL remain valid content.

#### Scenario: Tool decision or stream fails
- **WHEN** the provider fails before or after text output
- **THEN** the request emits a structured error, does not fall back to another ordinary answer, and does not commit the failed assistant response

### Requirement: Provider retries are bounded and selective
Non-stream requests and streams before first output SHALL share transient-error classification and at most three attempts with bounded backoff. Authentication, bad input and partial-output failures SHALL NOT be automatically retried. Tool side effects SHALL NOT be replayed by retries. TTS SHALL expose degradation while retaining text and SHALL NOT silently switch providers.

#### Scenario: Partial stream or authentication failure
- **WHEN** a stream has yielded text or the provider rejects credentials
- **THEN** no automatic replay occurs and the error identifies retryability and partial output

### Requirement: Optional capability state is observable
Health SHALL distinguish server availability from configured or degraded optional services, without exposing credentials or supplier exception bodies. Missing knowledge data SHALL NOT prevent available chat from running.

#### Scenario: Knowledge index is unavailable
- **WHEN** RAG initialization fails or has no loaded chunks and embeddings
- **THEN** health reports knowledge unavailable with a fixed reason while the server remains responsive

### Requirement: Observation temporal state belongs to its owner and source
Each connection SHALL own its observation budget, previous successful description and detector lifecycle. Only successful, current-source descriptions SHALL become bounded previous context. Source changes, explicit reset and disconnect SHALL invalidate temporal state. General and fallback observer prompts SHALL use one template.

#### Scenario: Two owners and source replacement
- **WHEN** different connections submit frames or one connection changes its source
- **THEN** budgets and previous context are isolated, and an old-source result cannot seed the new source

### Requirement: Observation filtering has one transport responsibility
Desktop WS observation SHALL trust the frontend frame-change gate and SHALL NOT repeat server filtering. Standalone callers MAY opt into the backend detector; corrupt images or missing decoder dependencies SHALL produce explicit errors rather than trigger model analysis. Tests SHALL exercise real small image bytes, temporal context and actual local transport behavior.

#### Scenario: First frontend-selected frame or invalid standalone image
- **WHEN** WS receives its first selected frame or a standalone detector cannot decode an image
- **THEN** the WS frame reaches analysis once, while the invalid image is rejected without calling vision
