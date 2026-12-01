"""Minimal MCP-over-HTTP client for the deployed fd-open-data-mcp service.

Change `multi-asset-trading`. The data layer is the deployed service, not a
local copy: this client performs the streamable-HTTP JSON-RPC handshake and
calls tools. It is synchronous (``requests``) and wrapped in
``asyncio.to_thread`` by the provider, so the event loop is never blocked by a
remote call.
"""

from __future__ import annotations

import json
import threading
from typing import Any


class McpError(RuntimeError):
    pass


class McpHttpClient:
    def __init__(self, url: str, token: str = "", timeout: float = 20.0) -> None:
        if not url:
            raise ValueError("MCP url is required")
        self._url = url
        self._token = token
        self._timeout = timeout
        self._session_id: str | None = None
        self._next_id = 0
        self._lock = threading.Lock()
        self._http = None  # lazy requests.Session

    # ---- transport ----

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    def _request(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        import requests

        if self._http is None:
            self._http = requests.Session()
        resp = self._http.post(
            self._url, json=payload, headers=self._headers(), timeout=self._timeout
        )
        sid = resp.headers.get("Mcp-Session-Id") or resp.headers.get("mcp-session-id")
        if sid:
            self._session_id = sid
        if resp.status_code >= 400:
            raise McpError(f"MCP HTTP {resp.status_code}: {resp.text[:300]}")
        if not resp.content:
            return None
        ctype = resp.headers.get("Content-Type", "")
        if "text/event-stream" in ctype:
            return self._parse_sse(resp.text, payload.get("id"))
        try:
            return resp.json()
        except ValueError:
            return None

    @staticmethod
    def _parse_sse(text: str, wanted_id: Any) -> dict[str, Any] | None:
        """Parse SSE events; a data field may span several lines.

        FastMCP splits a large JSON-RPC result across multiple ``data:`` lines
        (the newlines are legal whitespace inside JSON). Parsing each line alone
        truncates the payload — measured on ``list_entities`` (24KB → nine
        lines), which surfaced as an empty tool response.
        """
        events: list[str] = []
        data_lines: list[str] = []
        for line in text.splitlines():
            if line == "":
                if data_lines:
                    events.append("\n".join(data_lines))
                    data_lines = []
                continue
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip(" "))
        if data_lines:
            events.append("\n".join(data_lines))
        last = None
        for raw in events:
            try:
                msg = json.loads(raw)
            except ValueError:
                continue
            if wanted_id is None or msg.get("id") == wanted_id:
                last = msg
        return last

    def _initialize(self) -> None:
        if self._session_id is not None:
            return
        self._request(
            {
                "jsonrpc": "2.0",
                "id": self._id(),
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "fd-paper-trading", "version": "0"},
                },
            }
        )
        # Best effort; servers that don't require it return 202/empty.
        self._request({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def _id(self) -> int:
        with self._lock:
            self._next_id += 1
            return self._next_id

    # ---- public ----

    def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        self._initialize()
        msg = self._request(
            {
                "jsonrpc": "2.0",
                "id": self._id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            }
        )
        if msg is None:
            raise McpError(f"empty response from tool {name}")
        if "error" in msg:
            raise McpError(f"tool {name} error: {msg['error']}")
        result = msg.get("result") or {}
        if result.get("isError"):
            raise McpError(f"tool {name} returned an error: {result}")
        structured = result.get("structuredContent")
        if structured is not None:
            return structured
        for item in result.get("content") or []:
            if item.get("type") == "text":
                text = item.get("text") or ""
                try:
                    return json.loads(text)
                except ValueError:
                    return text
        return result
