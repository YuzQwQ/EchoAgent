## ADDED Requirements

### Requirement: Control leases require an explicit scoped decision
The system SHALL create a control lease only after the owning foreground chat client approves a dedicated request showing the safe target label, allowed actions/keys/buttons, effective duration, action and cycle limits, expiration, and emergency-stop behavior.

#### Scenario: User approves a lease request
- **WHEN** the owner explicitly approves an unexpired request whose target still matches
- **THEN** the system creates one memory-only lease with the exact frozen scope and starts no action beyond that scope

#### Scenario: User denies or dismisses the request
- **WHEN** the owner rejects, presses Escape, disconnects, or allows the request to expire
- **THEN** no lease is created and no continuous control action executes

### Requirement: Control leases are temporary, non-transferable, and non-renewing
Each lease SHALL be bound to one owner connection, one concrete window identity, one runtime mode, one allowlist, fixed limits, and one expiration and SHALL NOT survive reconnect, restart, transfer, or implicit renewal.

#### Scenario: Lease expires during a session
- **WHEN** the fixed expiration is reached
- **THEN** the lease is revoked before any next action and the session pauses or stops safely

#### Scenario: Another owner presents lease state
- **WHEN** a different connection attempts to use, resume, revoke, or renew the lease
- **THEN** the operation is rejected without changing authorization for the original owner

### Requirement: Revocation takes effect before further input
The system SHALL revoke the lease and signal input cancellation before processing stop, emergency stop, owner disconnect, target invalidation, application shutdown, policy disablement, or explicit revocation.

#### Scenario: Emergency stop is requested
- **WHEN** the user activates the configured emergency stop from either desktop mode or the global stop path
- **THEN** the lease becomes invalid immediately, pending actions are cancelled, and held input is released before additional model work

#### Scenario: Stop races with a proposed action
- **WHEN** revocation occurs after vision proposes an action but before native input begins
- **THEN** final policy/target validation rejects the action and no input is emitted

### Requirement: Lease confirmation uses the shared root interaction surface
The frontend SHALL present a pending lease decision through a shared root surface in daily and workbench modes and SHALL keep the same frozen request while the shell mode changes.

#### Scenario: User changes mode during lease review
- **WHEN** the client switches between daily and workbench before deciding
- **THEN** the same request and effective scope remain visible without creating a duplicate lease request

#### Scenario: Request contains unsupported or excessive scope
- **WHEN** the backend rejects or clamps requested limits before confirmation
- **THEN** the UI shows the effective bounded scope rather than the model's original wider request

### Requirement: Approved visual execution yields Echo foreground ownership
For an approved one-time visual window action, the Electron shell SHALL relinquish its always-on-top and foreground presentation before sending the approval decision and SHALL restore Echo without stealing focus after completion, error, disconnect, or a bounded timeout.

#### Scenario: User approves a frozen visual action
- **WHEN** the visual confirmation surface owns foreground focus and the user selects allow once
- **THEN** Echo hides before the approval reaches the backend so the exact frozen target can become foreground without a manual window switch

#### Scenario: Visual execution does not finish normally
- **WHEN** confirmation resolution disconnects, errors, or exceeds the shell timeout
- **THEN** Echo restores its prior presentation state and does not remain permanently hidden
