"""Flight search tool adapter (demo catalog for prototype, pluggable live API for final)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class FlightSearchParams(BaseModel):
    origin: str | None = None
    destination: str | None = None
    depart_date: str | None = None
    return_date: str | None = None
    passengers: int = Field(default=1, ge=1, le=9)
    cabin: str = "economy"
    currency: str = "RUB"
    params_version: int = 1


_DEMO_ROUTES: list[dict[str, Any]] = [
    {
        "id": "fl-101",
        "airline": "Turkish Airlines",
        "origin": "Москва (MOW)",
        "destination": "Стамбул (IST)",
        "depart_time": "09:40",
        "arrive_time": "14:55",
        "duration_min": 315,
        "stops": 0,
        "baggage": "23 кг включено",
        "price": 24800,
        "currency": "RUB",
        "score": 92,
    },
    {
        "id": "fl-102",
        "airline": "Pegasus Airlines",
        "origin": "Москва (MOW)",
        "destination": "Стамбул (IST)",
        "depart_time": "03:15",
        "arrive_time": "08:40",
        "duration_min": 325,
        "stops": 0,
        "baggage": "Только ручная кладь 8 кг",
        "price": 17900,
        "currency": "RUB",
        "score": 84,
    },
    {
        "id": "fl-103",
        "airline": "AZAL (через Баку)",
        "origin": "Москва (MOW)",
        "destination": "Стамбул (IST)",
        "depart_time": "11:20",
        "arrive_time": "19:50",
        "duration_min": 510,
        "stops": 1,
        "layover_min": 140,
        "baggage": "23 кг включено",
        "price": 21200,
        "currency": "RUB",
        "score": 76,
    },
    {
        "id": "fl-104",
        "airline": "S7 / Partner (тариф уточняется)",
        "origin": "Москва (MOW)",
        "destination": "Стамбул (IST)",
        "depart_time": "16:10",
        "arrive_time": "23:30",
        "duration_min": 440,
        "stops": 1,
        "layover_min": 115,
        "baggage": "20 кг включено",
        "price": None,
        "currency": "RUB",
        "score": 60,
    },
]


async def search_flights(params: FlightSearchParams) -> dict[str, Any]:
    """Search flight options. Returns missing_params if required fields are absent."""
    missing: list[str] = []
    if not params.origin:
        missing.append("origin")
    if not params.destination:
        missing.append("destination")
    if not params.depart_date:
        missing.append("depart_date")

    if missing:
        return {
            "status": "missing_params",
            "missing_fields": missing,
            "params_version": params.params_version,
            "is_demo": True,
            "options": [],
        }

    fetched_at = datetime.now(timezone.utc).isoformat()
    # Never relabel a fixed fixture as inventory for a different route or currency.
    if (params.origin.strip().casefold() not in {"москва", "moscow", "mow", "москва (mow)"}
            or params.destination.strip().casefold() not in {"стамбул", "istanbul", "ist", "стамбул (ist)"}
            or params.currency != "RUB" or params.cabin != "economy" or params.return_date):
        return {
            "status": "no_results", "options": [], "is_demo": True,
            "params_version": params.params_version,
            "message": "В демокаталоге нет такого варианта. Доступен маршрут Москва — Стамбул в одну сторону, эконом, RUB. Для других направлений проверьте сайт перевозчика.",
        }
    options = []
    for item in _DEMO_ROUTES:
        row = dict(item)
        row["depart_date"] = params.depart_date
        row["currency"] = params.currency
        row["is_demo"] = True
        row["source"] = "demo_flight_catalog"
        row["fetched_at"] = fetched_at
        options.append(row)

    return {
        "status": "ok",
        "is_demo": True,
        "source": "demo_flight_catalog",
        "fetched_at": fetched_at,
        "params_version": params.params_version,
        "currency": params.currency,
        "options": options,
    }
