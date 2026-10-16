## ADDED Requirements

### Requirement: Active control remains visible and stoppable across modes
The desktop UI SHALL expose an active visual-control indication and an immediately available stop command in both daily and workbench modes using the same ControlStore and Agent connection.

#### Scenario: Session runs in daily mode
- **WHEN** an authorized session is running while the character view is active
- **THEN** daily mode shows a compact target/state indicator and an accessible stop control without presenting the full workbench panel

#### Scenario: User switches modes during control
- **WHEN** the user opens or closes workbench during an active or paused session
- **THEN** control state and stop availability persist without reconnecting, restarting, or granting new authorization

### Requirement: Workbench provides bounded control-session operations
Workbench SHALL provide target selection, objective, effective lease scope, current lifecycle, last bounded observation/action/outcome, recent activity, and only state-valid start, pause, resume, and stop commands.

#### Scenario: No session is active
- **WHEN** the control view is available and no lease/session exists
- **THEN** the user can prepare a target and objective but cannot invoke pause, resume, or stop as if control were active

#### Scenario: Session pauses for safety
- **WHEN** target validation, confidence, verification, limit, or backend error pauses the session
- **THEN** workbench shows the bounded reason and offers only operations valid for the live lease and target state

### Requirement: Lease review communicates meaningful control scope
The shared lease dialog SHALL distinguish visual desktop control from ordinary one-time tool confirmation and SHALL present target, duration, allowed inputs, limits, and emergency-stop behavior before approval.

#### Scenario: Review a keyboard-only game lease
- **WHEN** the request allows only a bounded set of game keys
- **THEN** the dialog lists those effective keys and does not imply mouse, text, system shortcut, or other-window authority

#### Scenario: Scope does not fit compact daily presentation
- **WHEN** the lease detail exceeds the safe compact layout
- **THEN** the dialog remains readable through intentional wrapping or scrolling without hiding approve, deny, or Escape behavior

### Requirement: Control UI motion remains restrained and accessible
Control-state transitions SHALL use semantic status styling, coherent focus order, accessible names, and reduced-motion behavior without competing with Live2D or obscuring conversation controls.

#### Scenario: Emergency stop becomes available
- **WHEN** a session enters a controllable active state
- **THEN** the stop command is visually distinct, keyboard accessible, and stable in size without continuous decorative animation

#### Scenario: Reduced motion is enabled
- **WHEN** the operating environment requests reduced motion
- **THEN** control indicators update without nonessential pulsing, sliding, or repeated animation
