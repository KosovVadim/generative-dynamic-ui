"""A validated comparison surface for flight-search results."""

from datetime import date
from typing import Any

from ai_engine.catalog import A2UICatalog
from ai_engine.schemas import AnalysisResult


def demo_flight_surface(result: dict[str, Any], analysis: AnalysisResult, catalog: A2UICatalog) -> dict | None:
    required = {"Column", "Text", "Table", "DateTimeInput", "Button"}
    if not required <= catalog.components.keys() or not catalog.is_valid_action("search_flights"):
        return None
    offers = result.get("options", [])
    if result.get("status") != "ok" or result.get("is_demo") is not True or not offers:
        return None

    route = offers[0]
    depart = route["depart_date"]
    try:
        date_input = date.fromisoformat(depart).isoformat()
    except ValueError:
        date_input = ""
    return_date = analysis.flight_params.get("return_date") or analysis.parameters.get("return_date")
    title = f"{route['origin']} → {route['destination']} · {depart}"
    note = "Это демонстрационные варианты. Расписание, цены и наличие мест требуют проверки."
    if isinstance(return_date, str) and return_date:
        note += f" Обратный перелёт на {return_date} в таблицу не входит."
    columns = [
        {"key": "airline", "label": "Авиакомпания"},
        {"key": "depart_time", "label": "Вылет"},
        {"key": "arrive_time", "label": "Прилёт"},
        {"key": "duration_min", "label": "В пути, мин", "format": "number"},
        {"key": "stops", "label": "Пересадки", "format": "number"},
        {"key": "price", "label": f"Тариф, {result['currency']}", "format": "number"},
    ]
    return {
        "summary": f"Сравнение демонстрационных вариантов для направления {title}. {note}",
        "citations": [],
        "messages": [{"version": "1.0", "createSurface": {
            "surfaceId": "flights",
            "catalogId": catalog.catalog_id,
            "dataModel": {"user": {"date": date_input}, "server": {"offers": offers}},
            "components": [
                {"id": "root", "component": "Column", "children": ["title", "note", "offers", "dateInput", "searchBtn"]},
                {"id": "title", "component": "Text", "text": title},
                {"id": "note", "component": "Text", "text": note},
                {"id": "offers", "component": "Table", "columns": columns, "rows": {"@path": "/server/offers"}, "sortable": True},
                {"id": "dateInput", "component": "DateTimeInput", "label": "Другая дата вылета", "enableDate": True,
                 "value": {"@path": "/user/date"}},
                {"id": "searchBtn", "component": "Button", "child": "searchLabel", "action": {
                    "event": {"name": "search_flights", "context": {"date": {"@path": "/user/date"}}},
                }},
                {"id": "searchLabel", "component": "Text", "text": "Найти варианты на эту дату"},
            ],
        }}],
    }
