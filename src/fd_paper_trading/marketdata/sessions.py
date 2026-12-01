"""Exchange-session check for session-bound instruments.

Design D8 (`multi-asset-trading`): the calendar is an instrument attribute, and
the session window comes from the venue, not from a service-wide constant. There
is deliberately no holiday table here — the data source's coverage already
expresses closures, and a second calendar would be a second truth.
"""

from __future__ import annotations

from datetime import datetime, time
from zoneinfo import ZoneInfo

from .provider import Instrument

_CN_VENUES = {"XSHG", "XSHE"}
_US_VENUES = {"XNAS", "XNYS", "XASE", "ARCX", "BATS", "OTC"}

_CN_SESSIONS = ((time(9, 30), time(11, 30)), (time(13, 0), time(15, 0)))
_US_SESSIONS = ((time(9, 30), time(16, 0)),)


def is_market_open(instrument: Instrument, at: datetime | None = None) -> bool:
    """True when the venue's regular session contains ``at`` (default: now).

    Unknown venues are treated as open: refusing to trade a venue we have no
    session rule for would be a silent outage, and the quote-staleness guard
    still protects against trading a dead price.
    """
    venue = instrument.venue.upper()
    if venue in _CN_VENUES:
        tz, sessions = ZoneInfo("Asia/Shanghai"), _CN_SESSIONS
    elif venue in _US_VENUES:
        tz, sessions = ZoneInfo("America/New_York"), _US_SESSIONS
    else:
        return True

    now = at.astimezone(tz) if at is not None else datetime.now(tz)
    if now.weekday() >= 5:  # Saturday / Sunday
        return False
    current = now.time()
    return any(start <= current < end for start, end in sessions)
