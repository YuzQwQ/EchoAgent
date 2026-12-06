# frontend-design-system Specification

## Purpose
Define shared visual tokens, accessible controls, responsive layouts and restrained motion across the daily and workbench desktop interfaces.
## Requirements
### Requirement: Visual decisions use shared design tokens
The frontend SHALL define shared tokens for color, typography, spacing, radius, elevation, z-index and motion. Components MUST use semantic tokens for interactive and status states instead of accumulating unrelated literal values.

#### Scenario: A semantic status is rendered
- **WHEN** success, warning or error appears in chat, Trace or settings
- **THEN** each surface uses the same semantic color and accessible state treatment

#### Scenario: Theme values are adjusted
- **WHEN** a shared color or spacing token changes
- **THEN** dependent components update without editing independent historical selectors

### Requirement: Daily and workbench share identity but differ in density
Daily mode SHALL use restrained transparent overlays around the Live2D stage, while workbench SHALL use stable neutral surfaces optimized for repeated reading and action. Both modes MUST share typography, iconography, semantic colors and interaction states.

#### Scenario: View daily mode
- **WHEN** Echo is in daily mode
- **THEN** transparent materials are limited to controls over the stage and do not form multiple nested glass cards

#### Scenario: View workbench
- **WHEN** Echo is in workbench mode
- **THEN** conversation, navigation and controls use clear neutral surfaces and compact professional typography rather than a scaled-up floating window

### Requirement: Controls communicate state and remain operable
Buttons SHALL use familiar Lucide icons where available, include accessible names/tooltips when the icon is not self-explanatory, and expose hover, focus, active, disabled and error states. Text and icons MUST fit their controls without overlap at supported window sizes.

#### Scenario: Navigate with keyboard
- **WHEN** the user tabs through workbench controls
- **THEN** focus order is coherent and the focused control has a visible indicator

#### Scenario: A command is unavailable
- **WHEN** an operation cannot run because of connection or generation state
- **THEN** its disabled state is visible and it does not silently accept the action

### Requirement: Layout remains stable across supported sizes
Fixed-format UI elements SHALL use explicit responsive constraints, and daily/workbench layouts MUST avoid incoherent overlap at their minimum supported Electron bounds and common Windows display scaling values.

#### Scenario: Workbench reaches minimum size
- **WHEN** the window is resized to its supported minimum
- **THEN** conversation and composer remain usable, controls wrap or collapse intentionally, and no text overlaps adjacent content

#### Scenario: Dynamic content changes
- **WHEN** a long path, message, status or localized label appears
- **THEN** the container wraps, truncates or scrolls intentionally without shifting unrelated fixed controls

### Requirement: Motion explains state without distracting from Echo
Transitions SHALL be short and purposeful, covering view changes, message entry, composer growth and tool-state transitions. The UI MUST respect reduced-motion preference and MUST NOT use continuous decorative gradients, glowing blobs or animation that competes with Live2D.

#### Scenario: Reduced motion is requested
- **WHEN** the operating environment reports `prefers-reduced-motion: reduce`
- **THEN** nonessential transitions are removed or reduced to immediate state changes

#### Scenario: A tool finishes
- **WHEN** a visible tool card changes from running to success or failure
- **THEN** a restrained state transition communicates completion without moving surrounding layout unexpectedly

