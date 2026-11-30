# Spec Delta

## ADDED Requirements

### Requirement: A group MAY cap the notional value of a single position

A group's config SHALL support `max_position_value` (default unlimited). When set, a BUY order whose
resulting position notional at the current ask (`(current_quantity + order_quantity) × ask`)
exceeds the cap SHALL be rejected with `position_cap_exceeded`, and no order row SHALL be created.
SELL orders SHALL NOT be capped by this key.

#### Scenario: Oversized buy is rejected

- **WHEN** a user in a group with `max_position_value` set places a BUY that would push the symbol's
  position value above the cap
- **THEN** the order is rejected with `position_cap_exceeded` and no order is recorded

#### Scenario: A buy within the cap fills

- **WHEN** the resulting position value stays at or below the cap
- **THEN** the order proceeds normally

#### Scenario: Unlimited by default

- **WHEN** the group does not set `max_position_value`
- **THEN** buys of any size are allowed (subject to the other gates), unchanged from before

#### Scenario: Sells are not capped

- **WHEN** a SELL reduces the position
- **THEN** `max_position_value` does not reject it
