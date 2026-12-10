"""Tool whitelist, timeout guard, and untrusted output wrapper."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from tools.flights import FlightSearchParams, search_flights


ALLOWED_READ_ONLY_TOOLS: set[str] = {"search_docs", "search_flights"}


async def execute_tool_safely(
    tool_name: str,
    coro_factory: Callable[[], Awaitable[dict[str, Any]]],
    timeout_seconds: float = 4.0,
) -> dict[str, Any]:
    """Run an allowed read-only tool with timeout and untrusted tagging."""
    if tool_name not in ALLOWED_READ_ONLY_TOOLS:
        return {
            "status": "error",
            "error": f"Tool '{tool_name}' is not in the read-only whitelist.",
            "trusted": False,
        }

    try:
        result = await asyncio.wait_for(coro_factory(), timeout=timeout_seconds)
        return {**result, "trusted": False}
    except asyncio.TimeoutError:
        return {
            "status": "timeout",
            "error": f"Tool '{tool_name}' timed out after {timeout_seconds}s.",
            "trusted": False,
        }
    except Exception as exc:
        return {
            "status": "error",
            "error": f"Tool '{tool_name}' failed: {type(exc).__name__}",
            "trusted": False,
        }


async def run_flight_search(args: dict[str, Any], timeout_seconds: float = 4.0) -> dict[str, Any]:
    """Validate arguments and execute search_flights safely."""
    params = FlightSearchParams(**args)
    return await execute_tool_safely(
        "search_flights",
        lambda: search_flights(params),
        timeout_seconds=timeout_seconds,
    )
