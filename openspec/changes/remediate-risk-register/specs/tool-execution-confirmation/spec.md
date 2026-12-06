## ADDED Requirements

### Requirement: Pending confirmation state has bounded retention
Pending confirmations SHALL enforce monotonic expiration, at most one retained request per owner and at most 128 retained requests per Agent. Expired state SHALL be pruned on access or insertion. Disconnect and task cancellation SHALL invalidate owner state; consumed identifiers MUST NOT be reused.

#### Scenario: Pending capacity is reached
- **WHEN** a new owner requests confirmation while all slots are occupied by live requests
- **THEN** insertion fails explicitly without evicting another live confirmation or executing the protected tool

#### Scenario: Clock changes and owner isolation
- **WHEN** wall clock time changes or a different owner submits a confirmation
- **THEN** monotonic expiry remains authoritative and the wrong owner cannot consume the request
