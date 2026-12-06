## ADDED Requirements

### Requirement: Observation requires an explicit source choice
Observation SHALL remain stopped until the user selects one available window or display and starts observation. Enumeration SHALL avoid thumbnails and source selection SHALL remain process-local. No source or failure MUST fall back to the first display.

#### Scenario: Selection is absent or cancelled
- **WHEN** the selector opens without a selection or the user cancels it
- **THEN** no media stream is requested and no frame is sent

#### Scenario: User selects a source
- **WHEN** the user starts with a valid available source
- **THEN** the main process grants only that source to the trusted main frame and a persistent indicator identifies its name and type

### Requirement: Observation consent is revocable across asynchronous work
Stopping, changing source, navigation, disconnection, media failure or track termination SHALL invalidate outstanding starts, stop all tracks, cancel frame timers and prevent later frames. A new start SHALL require a new selection; missing sources MUST be rejected.

#### Scenario: Stop races with permission or playback
- **WHEN** the user stops before media acquisition or playback resolves
- **THEN** late tracks are stopped and observation never becomes active or sends a frame

#### Scenario: User revokes active observation
- **WHEN** the user stops from either shell mode or the selected source ends
- **THEN** the indicator clears, tracks stop and no further frames are transmitted

### Requirement: Observation does not grant desktop control
The selection UI SHALL explain transmission to the configured vision service and SHALL NOT create a control lease or permit keyboard/mouse actions. Existing backend target and execution authorization SHALL remain authoritative.

#### Scenario: A window is selected for observation
- **WHEN** observation begins for a window
- **THEN** no input tool or visual control session becomes authorized implicitly
