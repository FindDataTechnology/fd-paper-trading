"""Tests for fd-paper-trading MCP server."""

import os
from decimal import Decimal
from unittest.mock import Mock, patch

import pytest
import requests
from fastmcp.exceptions import ToolError

# Set env var before importing server module
os.environ["PAPER_TRADING_API_TOKEN"] = "test-token"

from fd_paper_trading.mcp.server import _unavailable_message


@pytest.mark.parametrize(
    "code",
    [
        "invalid_limit",
        "invalid_filter",
        "invalid_timeframe",
        "invalid_mode",
        "invalid_quantity",
        "not_cancellable",
        "insufficient_buying_power",
        "insufficient_position",
        "unknown_instrument",
        "no_quote",
        "asset_class_not_allowed",
        "user_inactive",
        "email_exists",
        "name_exists",
        "validation_error",
        "invalid_method",
        "invalid_input",
        "not_comparable",
    ],
)
def test_caller_input_and_business_rejections_are_non_retryable(code):
    message = _unavailable_message({"code": code, "message": "rejected"})
    assert message.startswith(f"invalid_input: {code}: "), message


@pytest.mark.parametrize(
    "code",
    [
        "connection_error",
        "connect_timeout",
        "read_timeout",
        "api_error",
        "internal_error",
        "service_unavailable",
        "bad_gateway",
        "500",
        "http_503",
    ],
)
def test_connection_timeout_and_5xx_are_retryable(code):
    message = _unavailable_message({"code": code, "message": "unavailable"})
    assert message.startswith(f"upstream_unavailable: {code}: "), message


@pytest.mark.parametrize("code", ["rate_limited", "429"])
def test_rate_limit_is_retryable_with_backoff(code):
    message = _unavailable_message({"code": code, "message": "slow down"})
    assert message.startswith(f"rate_limited: {code}: "), message
    assert not message.startswith("invalid_input:"), message


def test_not_found_unchanged():
    assert _unavailable_message({"code": "not_found", "message": "gone"}).startswith(
        "not_found: not_found: "
    )


@patch("fd_paper_trading.mcp.server.requests.get")
def test_read_tool_surfaces_input_error_as_invalid(mock_get):
    from fd_paper_trading.mcp.server import list_strategy_runs

    response = Mock()
    response.status_code = 400
    response.json.return_value = {
        "error": {"code": "invalid_filter", "message": "bad mode"}
    }
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=response
    )
    mock_get.return_value = response

    with pytest.raises(ToolError) as exc:
        list_strategy_runs(mode="BOGUS")

    assert str(exc.value).startswith("invalid_input: invalid_filter: "), str(exc.value)


@patch("fd_paper_trading.mcp.server.requests.post")
def test_place_order_keeps_raw_error_dict(mock_post):
    """Direct-dict order paths must not gain an MCP classification prefix."""
    from fd_paper_trading.mcp.server import place_order

    response = Mock()
    response.status_code = 400
    response.json.return_value = {
        "error": {"code": "insufficient_buying_power", "message": "no cash"}
    }
    response.raise_for_status.side_effect = requests.exceptions.HTTPError(
        response=response
    )
    mock_post.return_value = response

    result = place_order(
        account_id="acc-1", symbol="AAPL", side="BUY", order_type="MARKET", quantity=Decimal("1")
    )
    assert result == {
        "error": True,
        "code": "insufficient_buying_power",
        "message": "no cash",
    }


@patch("fd_paper_trading.mcp.server.requests.post")
def test_place_order_success(mock_post):
    """Test successful order placement."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"id": "order-1", "status": "FILLED"}
    mock_response.raise_for_status = Mock()
    mock_post.return_value = mock_response

    from fd_paper_trading.mcp.server import place_order

    result = place_order(
        account_id="550e8400-e29b-41d4-a716-446655440000",
        symbol="AAPL",
        side="BUY",
        order_type="MARKET",
        quantity=Decimal("10"),
    )

    assert result["success"] is True
    assert result["order"]["status"] == "FILLED"


@patch("fd_paper_trading.mcp.server.requests.delete")
def test_cancel_order_success(mock_delete):
    """Test successful order cancellation."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"id": "order-1", "status": "CANCELLED"}
    mock_response.raise_for_status = Mock()
    mock_delete.return_value = mock_response

    from fd_paper_trading.mcp.server import cancel_order

    result = cancel_order(order_id="order-1")

    assert result["success"] is True
    assert result["order"]["status"] == "CANCELLED"


@patch("fd_paper_trading.mcp.server.requests.get")
def test_list_accounts_success(mock_get):
    """Test successful account listing."""
    mock_response = Mock()
    mock_response.status_code = 200
    mock_response.json.return_value = [
        {"id": "acc-1", "name": "Primary", "cash_balance": 10000.0}
    ]
    mock_response.raise_for_status = Mock()
    mock_get.return_value = mock_response

    from fd_paper_trading.mcp.server import list_accounts

    results = list_accounts()

    assert len(results) == 1
    assert results[0]["name"] == "Primary"


if __name__ == "__main__":
    test_place_order_success()
    test_cancel_order_success()
    test_list_accounts_success()
    print("All tests passed!")
