## ADDED Requirements

### Requirement: Discovery owner retention is bounded
Discovery state SHALL retain at most 256 owners with a 30 minute idle monotonic TTL, preserve the existing per-owner name limit and clear disconnected owner state. Capacity eviction SHALL affect only cached discovery hints, never grant new capabilities.

#### Scenario: Idle or excess owners exist
- **WHEN** discovery state is read or updated after expiry or capacity is reached
- **THEN** stale or least-recently-used owner hints are removed while retained owners remain isolated
