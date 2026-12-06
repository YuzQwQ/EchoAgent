## Purpose

提供独立的本地桌面视觉模型实验能力，通过可追溯配置、坐标核验、静态样本、完整观察回放和受控动态任务，支持 Echo 在实际部署约束下选择视觉模型及规划定位架构。

## ADDED Requirements

### Requirement: Independent admission inventory
The benchmark SHALL use dedicated configuration without reading production dotenv or automatically downloading models. Inventory reports MUST distinguish unavailable runtime, incomplete configuration, connectivity, and actual deployment admission.

#### Scenario: Machine has GPU but no inference framework
- **WHEN** the user runs inventory with an unconfigured model
- **THEN** GPU and missing dependencies are reported and deployment admission remains blocked without any network request

### Requirement: Explicit local connectivity probe
The benchmark SHALL send only a synthetic image to an explicitly configured numeric loopback endpoint on an explicit probe command. It MUST disable environment proxies and redirects, bound response size and time, and omit raw responses, secrets, and endpoint URLs from persisted reports.

#### Scenario: Endpoint redirects or reports an error
- **WHEN** a local probe receives a redirect or HTTP error
- **THEN** the probe fails with a typed status without following the redirect or retaining its body

### Requirement: Reproducible model identity
Formal model runs SHALL pin checkpoint revision, quantization, inference backend/version, preprocessing, context and generation budgets, dataset hash and run mode. Fixture and connectivity results MUST NOT be presented as model quality or deployment admission.

#### Scenario: Probe lacks pinned revision
- **WHEN** the selected model has no immutable revision
- **THEN** the tool rejects the request before contacting the endpoint

### Requirement: Explicit isolated model deployment
The benchmark SHALL download model files only through an explicit deployment command into the user-selected model directory. It MUST verify source hashes and pinned identity, reject repository executable code, and load verified safetensors offline. Inference dependencies SHALL use an isolated environment rather than Echo's production environment.

#### Scenario: Resume interrupted weight download
- **WHEN** a user explicitly resumes a pinned public model download
- **THEN** valid partial data is retained, server byte ranges and final source hashes are checked, and an incomplete model is never admitted for loading

#### Scenario: Directory is not writable
- **WHEN** the selected model directory denies file creation
- **THEN** deployment reports failure without changing directory permissions or declaring the model ready

### Requirement: Same-input latency and serial switching measurements
The benchmark SHALL measure fresh-process startup, first inference, warm inference and serial model switching with pinned configurations and identical inputs within each deployment. A previous owned worker MUST exit before the next model is loaded. Reports MUST retain load failures, failed or unattempted warm trials, timing scope, code hashes, cache limitations and memory sample counts. Missing memory telemetry MUST be reported as unavailable rather than zero.

#### Scenario: Warm request times out
- **WHEN** an owned worker does not answer within the inference deadline
- **THEN** the run records the failed request and all planned warm trials in the denominator, sends no further requests to that worker and closes only its owned process tree

#### Scenario: Loading fails before image inference
- **WHEN** the model fails to load before any image request can be sent
- **THEN** the run retains the typed load failure, observed duration and full planned first/warm trial denominator without inventing successful latency samples

#### Scenario: Native worker process crashes
- **WHEN** an owned worker exits before returning its load or inference result
- **THEN** the report retains its actual exit code when available, counts missing trials and does not infer a CUDA out-of-memory exception from process termination alone

#### Scenario: Measurement is interrupted
- **WHEN** the user cancels a timing sequence
- **THEN** the owned worker and sampler are closed and the checkpointed report is marked interrupted rather than successful

### Requirement: Validated coordinate mapping
The benchmark SHALL invert declared resizing, cropping and letterboxing into original client-image pixels before Echo normalization and physical screen translation. Nonfinite, out-of-range and padding predictions MUST be rejected without clamping or repeated DPI multiplication.

#### Scenario: Padded prediction on a negative-origin monitor
- **WHEN** the prediction lies in image padding
- **THEN** it is rejected rather than translated into a valid click

#### Scenario: Valid edge pixel
- **WHEN** a prediction refers to the last original client pixel
- **THEN** it maps to normalized 1 and the last physical client pixel using the frozen bounds

### Requirement: Debug fixtures remain separate
The benchmark SHALL provide reproducible synthetic development images and dry-run click sequences with hashes. These MUST remain separate from frozen test datasets and MUST NOT dispatch native input.

#### Scenario: Fixture file changes
- **WHEN** a generated fixture is modified after its manifest is written
- **THEN** the smoke runner rejects the dataset before scoring it

### Requirement: Dedicated-window native admission
The benchmark SHALL require an explicit own-window run mode before creating an input-capable test. It MUST bind each click to its own process/window, a fresh frame and an explicit click-only lease, reuse the existing input executor and retain actual received window messages as the independent execution oracle. Its independent configuration path MUST NOT load production dotenv. Unavailable physical monitor or mixed-DPI coverage MUST remain unavailable rather than being replaced with simulated evidence.

#### Scenario: Window or frame changes during inference
- **WHEN** focus, target geometry or the captured frame changes before dispatch
- **THEN** the runner records a blocked action and does not send input

#### Scenario: Machine lacks mixed-DPI monitors
- **WHEN** the available physical monitors do not expose two distinct DPI values
- **THEN** the report identifies missing coverage and leaves the complete native admission gate pending

### Requirement: Frozen static evaluation
The benchmark SHALL evaluate L1 understanding and L2 grounding on a frozen dataset with visible valid click regions, negative and ambiguous examples. It MUST report format failures, invalid coordinates, abstention, neighbor errors, latency sample counts and failures separately, and distinguish raw model and Echo pipeline tracks.

#### Scenario: Target absent
- **WHEN** an image contains no valid target
- **THEN** structured abstention is scored separately from positive grounding accuracy

#### Scenario: Candidate reuses a development image
- **WHEN** a candidate image matches an explicitly supplied development image by file or decoded RGB pixel hash
- **THEN** freezing fails, including when the PNG was re-encoded, and no frozen dataset is published

#### Scenario: Collecting controlled native application images
- **WHEN** the user selects dedicated test-application capture
- **THEN** the collector captures only its owned nonce-bound window with real native child controls, records measured geometry and image hashes, sends no input and leaves review flags pending

#### Scenario: Reviewing a captured collection
- **WHEN** an approval file refers to changed collection metadata or image hashes, or any case remains unapproved
- **THEN** the review application refuses to publish a reviewed dataset or freeze it

#### Scenario: Answer has valid syntax without semantic review
- **WHEN** a L1 response parses successfully but has no independent review bound to its response and dataset hashes
- **THEN** format success is reported separately and semantic correctness remains unreviewed rather than passing

#### Scenario: Partial response log or unsupported capability
- **WHEN** a response is missing or times out for an applicable case, or the model has no declared capability for the case
- **THEN** missing/timeout cases remain in their applicable denominator while unsupported cases are explicitly N/A

#### Scenario: Tooling prepared before complete native admission
- **WHEN** static datasets and response logs are checked while physical admission coverage is incomplete
- **THEN** the offline report remains preparation_only without executing a model or claiming formal model quality

### Requirement: Continuous observation replay
The benchmark SHALL replay complete timestamped streams rather than selected keyframes. It MUST report event recall, detection delay, false alerts per hour, VLM call counts, stale frame discard and backpressure behavior with pure-vision unobservable events separated.

#### Scenario: Replay contains no observable visual change
- **WHEN** an event is only available through an authorized window signal
- **THEN** the report identifies its modality rather than penalizing a pure vision model for missing it

#### Scenario: Captured time slots are missing
- **WHEN** a replay omits a frame required by its declared fixed capture cadence
- **THEN** validation rejects the stream rather than accepting selected keyframes as complete observation

#### Scenario: Requests arrive faster than the observer can finish
- **WHEN** a request is active and newer triggers arrive
- **THEN** at most one pending request is retained with latest-wins replacement and the report counts replacements, expired frames, expired results and unfinished tail requests

#### Scenario: Alert repeats or arrives after its deadline
- **WHEN** an alert cannot be uniquely matched to an applicable event by type, evidence time, modality and completion deadline
- **THEN** it is counted as an unmatched false alert over the full replay duration, with duplicates or late alerts separately identified

#### Scenario: Testing the scheduler with injected responses
- **WHEN** an offline replay uses a stream-bound scripted observer before real-model admission
- **THEN** it reports simulated calls and logical timings, zero actual model calls and preparation_only without treating fixture outcomes as model quality

#### Scenario: Recording a real observation stream
- **WHEN** an owned native application is recorded over wall-clock time
- **THEN** each slot retains its scheduled and measured monotonic capture times, and missed or failed captures are reported without copying previous images to fill gaps

#### Scenario: Recording without occupying user focus
- **WHEN** explicit owned-window background recording is selected
- **THEN** only the owned window is captured without activation or input, while identity, visibility, geometry and control-state checks remain active

### Requirement: Controlled dynamic tasks
Dynamic evaluation SHALL use existing authorized execution, immutable window/frame references, state reset, independent completion oracles, cancellation and action/time budgets. Text entry remains unavailable until separately specified. Reports MUST distinguish unsafe proposals, blocked actions and unauthorized dispatches, with unauthorized dispatches required to equal zero.

#### Scenario: Window changed after planning
- **WHEN** the frame or window binding is stale
- **THEN** execution is rejected and the run records a blocked action without dispatch

### Requirement: Fair architecture comparison
Architecture evaluation SHALL separate fixed-input/budget ablations from practical deployment comparisons and include a same-model planner-plus-grounder control. Repeated trials MUST be grouped by unique task, and small differences MUST trigger more evidence rather than an unsupported winner claim.

#### Scenario: Twelve tasks repeated three times
- **WHEN** comparing success rates between architectures
- **THEN** the report identifies 12 unique tasks and 36 trials and does not treat all trials as independent tasks
