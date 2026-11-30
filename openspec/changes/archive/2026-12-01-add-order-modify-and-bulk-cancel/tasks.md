# Tasks

## 1. Repository + service

- [x] 1.1 `OrderRepository.list_active_for_account(account_id, user_id)` — non-terminal orders of
  an account, ownership joined in SQL, newest first. Verify: unit test seeds two users' orders and
  asserts only the owner's active orders return.
- [x] 1.2 `PaperExecutionService.replace_order(session, order, *, quantity=None, limit_price=None,
  stop_price=None, client_order_id=None)` — validate `status == OPEN` else `OrderRejected(
  "not_modifiable")`; copy unspecified fields; `cancel_order(order)` then `place_order(...)` on the
  same account/symbol/side/order_type. Verify: unit test that a rejected replacement leaves the
  original `OPEN`, and a success cancels the original.

## 2. API

- [x] 2.1 `OrderModify` schema (`quantity>0?`, `limit_price>0?`, `stop_price>0?`,
  `client_order_id?`).
- [x] 2.2 `PATCH /orders/{id}` route: 404 if not the caller's order; call `replace_order`; commit;
  broadcast cancel(old)+order(new); return the new `OrderOut` with `replaces_order_id`.
- [x] 2.3 `DELETE /accounts/{account_id}/orders` route: owner-scoped active list; cancel each;
  commit; broadcast; return `list[OrderOut]` of cancelled.
- [x] 2.4 Add `replaces_order_id: uuid.UUID | None = None` to `OrderOut` (response-only).

## 3. Tests

- [x] 3.1 `tests/test_order_modify.py`: amend price success; amend quantity success; not-OPEN →
  409; rejected replacement rolls back; unspecified fields carry over.
- [x] 3.2 bulk cancel: cancels all OPEN; idempotent second call empty; foreign account returns
  empty list not 403.
- [x] 3.3 Run `uv run pytest tests/test_order_modify.py tests/test_orders.py -q` — green.

## 4. Close out

- [x] 4.1 `openspec validate add-order-modify-and-bulk-cancel --strict` green.
- [x] 4.2 Archive after merge.
