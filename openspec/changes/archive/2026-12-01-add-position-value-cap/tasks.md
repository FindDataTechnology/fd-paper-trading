# Tasks

## 1. Config

- [x] 1.1 `DEFAULT_GROUP_CONFIG["max_position_value"] = None`.

## 2. Enforcement

- [x] 2.1 `PaperExecutionService._check_position_cap(session, account, instrument_id, side,
  quantity, quote)` — BUY-only, no-op when cap is None, projects `(current+new)*ask`, rejects
  `position_cap_exceeded`.
- [x] 2.2 Call it in `place_order` after `_check_buying_power`, before the order row is created.

## 3. Tests

- [x] 3.1 `tests/test_group_limits.py`: oversized buy rejected; within-cap buy fills; default
  unlimited; sell not capped.
- [x] 3.2 Run `pytest tests/test_group_limits.py tests/test_orders.py -q` — green.

## 4. Close out

- [x] 4.1 `openspec validate add-position-value-cap --strict` green; archive.
