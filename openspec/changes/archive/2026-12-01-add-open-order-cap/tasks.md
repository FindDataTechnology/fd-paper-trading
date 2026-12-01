# Tasks

## 1. Config + enforcement

- [x] 1.1 `DEFAULT_GROUP_CONFIG["max_open_orders"] = None`.
- [x] 1.2 `_enforce_group_limits`: when the cap is set and the account's non-terminal order count
  is `>=` it, raise `OrderRejected("open_order_cap", ...)`.

## 2. Tests

- [x] 2.1 `tests/test_group_limits.py`: at-cap rejects a new resting order; below-cap proceeds;
  default unlimited; amend at cap not rejected.
- [x] 2.2 Run `pytest tests/test_group_limits.py tests/test_order_modify.py -q` — green.

## 3. Close out

- [x] 3.1 validate --strict green; archive.
