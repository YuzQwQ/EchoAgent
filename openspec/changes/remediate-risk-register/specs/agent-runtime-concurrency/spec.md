## ADDED Requirements

### Requirement: Shared Agent work is serialized outside the event loop
The runtime SHALL consume synchronous Agent generators and observer model calls outside the ASGI event loop. Requests sharing an Agent SHALL execute serially across the whole generator, with bounded transport buffering. Background tasks SHALL retain separate Agents.

#### Scenario: A model request blocks
- **WHEN** a chat model is waiting for a synchronous provider response
- **THEN** another WebSocket can receive control or validation responses, HTTP health remains responsive, and the shared Agent does not run a second chat concurrently

#### Scenario: Streaming and TTS progress
- **WHEN** a worker emits trace and text while synthesis runs
- **THEN** events are sent through thread-safe bounded delivery and TTS can progress without waiting for the model stream to finish

### Requirement: Disconnection invalidates in-flight work
The runtime SHALL detect disconnect while a model call is in flight, cancel connection-owned work cooperatively, and reject later output, new tool dispatch, confirmation insertion and assistant history commits from that request.

#### Scenario: Client disconnects during generation
- **WHEN** the socket disconnects before the synchronous call returns
- **THEN** connection-owned confirmations and discovery state are cleared and the late result produces no assistant history or further tool operation

### Requirement: Summary worker shutdown is bounded
Each Agent SHALL coalesce summary triggers to one worker, support a bounded shutdown wait and flush completed memory; a worker exceeding the shutdown wait SHALL be prevented from committing later.

#### Scenario: Shutdown during a blocked summary
- **WHEN** the summary provider does not return before the shutdown wait expires
- **THEN** shutdown returns after the bounded wait and the later result is discarded
