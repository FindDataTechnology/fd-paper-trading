"""Per-account live-execution gate.

Live routing is **off by default**, testnet-first, and carries only a credential
*reference* — never the secret — so status responses and logs can never echo a
key. The runtime itself (Nautilus) is not part of the base deployment; an
enabled account still gets ``live_runtime_unavailable`` until that extra is
installed, which keeps "enabled" from implying "orders went out".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

ENVIRONMENTS = ("testnet", "production")


class LiveGateError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        super().__init__(message)


@dataclass(frozen=True)
class LiveStatus:
    enabled: bool
    venue: str = ""
    environment: str = ""
    credentials_configured: bool = False
    held: bool = False
    held_reason: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "enabled": self.enabled,
            "venue": self.venue,
            "environment": self.environment,
            "credentials_configured": self.credentials_configured,
            "held": self.held,
            "held_reason": self.held_reason,
        }


def _block(account) -> dict:
    return dict(getattr(account, "live_execution", None) or {})


def status(account) -> LiveStatus:
    block = _block(account)
    return LiveStatus(
        enabled=bool(block.get("enabled")),
        venue=str(block.get("venue") or ""),
        environment=str(block.get("environment") or ""),
        credentials_configured=bool(block.get("credential_ref")),
        held=bool(block.get("held")),
        held_reason=str(block.get("held_reason") or ""),
    )


def enable(
    account,
    *,
    venue: str,
    environment: str,
    credential_ref: str,
    production_enabled: bool = False,
) -> LiveStatus:
    if not venue:
        raise LiveGateError("invalid_venue", "venue is required")
    if environment not in ENVIRONMENTS:
        raise LiveGateError("invalid_environment", f"environment must be one of {ENVIRONMENTS}")
    if not credential_ref:
        raise LiveGateError("missing_credentials", "a credential reference is required")
    if environment == "production" and not production_enabled:
        raise LiveGateError(
            "production_disabled",
            "production live routing is disabled; use testnet until an operator enables it",
        )
    account.live_execution = {
        "enabled": True,
        "venue": venue,
        "environment": environment,
        "credential_ref": credential_ref,
    }
    return status(account)


def disable(account) -> LiveStatus:
    account.live_execution = {"enabled": False}
    return status(account)


def assert_live_allowed(account) -> LiveStatus:
    state = status(account)
    if not state.enabled:
        raise LiveGateError("live_not_enabled", "live execution is not enabled for this account")
    if not state.credentials_configured:
        raise LiveGateError("missing_credentials", "live execution has no credential reference")
    if state.held:
        # A failed reconciliation holds routing until a clean one clears it.
        raise LiveGateError("live_held", state.held_reason or "live execution is held")
    return state
