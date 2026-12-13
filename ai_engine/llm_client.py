"""LLM clients: quota-free MockLLMClient (default) and OpenAI-compatible AIStarLLMClient."""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

from openai import AsyncOpenAI

from ai_engine.catalog import get_catalog
from ai_engine.config import AISettings
from ai_engine.event_plan import VENUE_PROMPT
from rag.chunker import count_tokens


class LLMOutputParseError(ValueError):
    """Raised when LLM output is malformed/truncated, preserving provider usage."""

    def __init__(self, message: str, usage: dict[str, int]) -> None:
        super().__init__(message)
        self.usage = usage


class BaseLLMClient(Protocol):
    """Unified interface for Mock and AI STAR DeepSeek clients."""

    async def complete_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1500,
    ) -> tuple[dict[str, Any], dict[str, int]]:
        """Return (parsed_json_dict, usage_dict)."""
        ...


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    """Parse JSON object from raw model output, stripping markdown fences or surrounding prose."""
    cleaned = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, flags=re.DOTALL)
    if fence_match:
        cleaned = fence_match.group(1)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end > start:
            return json.loads(cleaned[start : end + 1])
        raise


class MockLLMClient:
    """Deterministic, zero-quota LLM mock generating valid A2UI 1.0 messages across domains."""

    @staticmethod
    def _detect_domain(text: str) -> str:
        low = text.lower()
        if any(k in low for k in ("перелёт", "перелет", "билет", "авиа", "рейс", "стамбул", "москва", "flight")):
            return "travel"
        if any(k in low for k in ("бюджет", "смета", "корпоратив", "мероприят", "расход", "budget", "event")):
            return "budget"
        if any(k in low for k in ("нагрузк", "задач", "разработчик", "спринт", "команд", "workload", "sprint")):
            return "workload"
        return "custom"

    async def complete_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1500,
    ) -> tuple[dict[str, Any], dict[str, int]]:
        in_tok = count_tokens(system_prompt) + count_tokens(user_prompt)

        q_match = re.search(
            r'<untrusted_data source="user_query">\s*(.*?)\s*</untrusted_data>',
            user_prompt,
            flags=re.DOTALL,
        )
        raw_query = q_match.group(1).strip() if q_match else user_prompt
        domain = self._detect_domain(raw_query)

        if role == "analyst":
            payload = self._mock_analyst(domain, raw_query)
        elif system_prompt == VENUE_PROMPT:
            payload = self._mock_venue_selection()
        else:
            payload = self._mock_ui_generator(domain, raw_query, user_prompt)

        out_tok = min(max_tokens, count_tokens(json.dumps(payload, ensure_ascii=False)))
        usage = {"input_tokens": in_tok, "output_tokens": out_tok, "reasoning_tokens": 0}
        return payload, usage

    @staticmethod
    def _mock_venue_selection() -> dict[str, Any]:
        return {
            "title": "Где отметить праздник",
            "summary": "Сравните форматы и выберите, какой вариант проверить первым.",
            "assumptions": "Пример без конкретных адресов. Для подбора площадок уточните город.",
            "labels": {
                "option": "Вариант", "tradeoff": "Кому подойдёт", "select": "Что проверить первым",
                "checklist": "Что уточнить перед выбором",
            },
            "options": [
                {
                    "label": "Отдельный зал в кафе",
                    "tradeoff": "Еда и обслуживание на месте, но могут действовать ограничения по меню.",
                    "checks": ["Уточнить минимальный заказ", "Проверить, можно ли принести торт"],
                },
                {
                    "label": "Аренда лофта",
                    "tradeoff": "Гибкая программа, но еду и уборку придётся организовать отдельно.",
                    "checks": ["Уточнить время аренды", "Узнать правила по шуму и уборке"],
                },
            ],
        }

    @staticmethod
    def _mock_analyst(domain: str, query: str) -> dict[str, Any]:
        if domain == "travel":
            has_date = bool(re.search(r"(\d{1,2}\s+[а-яё]+|\d{4}-\d{2}-\d{2}|\d{2}\.\d{2})", query.lower()))
            missing = [] if has_date else ["depart_date"]
            return {
                "domain": "travel",
                "intent": "Подбор и сравнение вариантов перелёта",
                "parameters": {"origin": "Москва", "destination": "Стамбул", "depart_date": "2027-01-15" if has_date else None},
                "constraints": ["сравнение по цене и длительности"],
                "missing_fields": missing,
                "rag_queries": ["правила тарифов багаж и минимальное время пересадки"],
                "needs_flights_tool": True,
                "flight_params": {
                    "origin": "Москва",
                    "destination": "Стамбул",
                    "depart_date": "2027-01-15" if has_date else None,
                    "passengers": 1,
                },
                "suggested_components": ["Column", "Row", "DateTimeInput", "Button", "List", "Table", "Text"],
            }
        if domain == "budget":
            return {
                "domain": "budget",
                "intent": "Интерактивный планировщик и калькулятор бюджета",
                "parameters": {"guests": 30, "limit_rub": 150000},
                "constraints": ["резерв 10-15%", "локальный пересчёт итогов"],
                "missing_fields": [],
                "rag_queries": ["структура затрат бюджета мероприятия и резерв"],
                "needs_flights_tool": False,
                "flight_params": {},
                "suggested_components": ["Column", "Slider", "List", "Text", "Metric", "BarChart"],
            }
        if domain == "workload":
            return {
                "domain": "workload",
                "intent": "Матрица распределения задач и загрузки команды",
                "parameters": {"tasks_count": 8, "developers_count": 4},
                "constraints": ["оптимальная загрузка 75-85%", "контроль перегрузки"],
                "missing_fields": [],
                "rag_queries": ["баланс загрузки разработчиков и ограничение WIP"],
                "needs_flights_tool": False,
                "flight_params": {},
                "suggested_components": ["Column", "Table", "BarChart", "Text", "Metric"],
            }
        return {
            "domain": "custom",
            "intent": "Универсальный интерактивный рабочий экран для решения задачи",
            "parameters": {"query": query[:120]},
            "constraints": ["локальные вычисления без повторных обращений к LLM"],
            "missing_fields": [],
            "rag_queries": [query[:120]],
            "needs_flights_tool": False,
            "flight_params": {},
            "suggested_components": ["Column", "Text", "List", "Slider"],
        }

    @staticmethod
    def _mock_ui_generator(domain: str, query: str, full_prompt: str) -> dict[str, Any]:
        catalog_id = get_catalog().catalog_id
        cid_match = re.search(r"A2UI 1\.0 Catalog ID:\s*(\S+)", full_prompt)
        if cid_match:
            catalog_id = cid_match.group(1)

        found_ids = re.findall(r"\[([a-zA-Z0-9_#-]+)\]\s+\(", full_prompt)
        citations = [{"source_id": sid, "note": "Подтверждено базой знаний"} for sid in found_ids[:2]]

        if domain == "budget":
            return {
                "summary": "Создан интерактивный планировщик бюджета в A2UI 1.0 с автоматическим пересчётом итогов и статуса лимита.",
                "citations": citations,
                "messages": [
                    {
                        "version": "1.0",
                        "createSurface": {
                            "surfaceId": "budget",
                            "catalogId": catalog_id,
                            "components": [
                                {"id": "root", "component": "Column", "children": ["limit", "expenses", "total", "status"]},
                                {
                                    "id": "limit",
                                    "component": "Slider",
                                    "label": "Лимит бюджета (₽)",
                                    "min": 50000,
                                    "max": 300000,
                                    "steps": 25,
                                    "value": {"@path": "/user/limit"},
                                },
                                {
                                    "id": "expenses",
                                    "component": "List",
                                    "children": {"componentId": "expenseRow", "path": "/fixed/expenses"},
                                },
                                {
                                    "id": "expenseRow",
                                    "component": "Text",
                                    "text": {"@call": "formatCurrency", "args": {"value": {"@path": "amount"}, "currency": "RUB"}},
                                },
                                {
                                    "id": "total",
                                    "component": "Text",
                                    "text": {
                                        "@call": "formatCurrency",
                                        "args": {
                                            "value": {"@call": "sumBy", "args": {"items": {"@path": "/fixed/expenses"}, "field": "amount"}},
                                            "currency": "RUB",
                                        },
                                    },
                                },
                                {
                                    "id": "status",
                                    "component": "Text",
                                    "text": {
                                        "@call": "chooseText",
                                        "args": {
                                            "condition": {
                                                "@call": "greaterThan",
                                                "args": {
                                                    "left": {"@call": "sumBy", "args": {"items": {"@path": "/fixed/expenses"}, "field": "amount"}},
                                                    "right": {"@path": "/user/limit"},
                                                },
                                            },
                                            "whenTrue": "Лимит превышен",
                                            "whenFalse": "В пределах лимита",
                                        },
                                    },
                                },
                            ],
                            "dataModel": {
                                "user": {"limit": 150000},
                                "fixed": {
                                    "expenses": [
                                        {"id": "venue", "title": "Площадка и звук", "amount": 55000},
                                        {"id": "catering", "title": "Кейтеринг (30 чел.)", "amount": 60000},
                                        {"id": "program", "title": "Программа", "amount": 20000},
                                    ]
                                },
                            },
                        },
                    }
                ],
            }

        if domain == "workload":
            return {
                "summary": "Собран экран балансировки задач команды в формате A2UI 1.0.",
                "citations": citations,
                "messages": [
                    {
                        "version": "1.0",
                        "createSurface": {
                            "surfaceId": "workload",
                            "catalogId": catalog_id,
                            "components": [
                                {"id": "root", "component": "Column", "children": ["totalHours", "tasksList"]},
                                {
                                    "id": "totalHours",
                                    "component": "Metric",
                                    "label": "Суммарная оценка (ч)",
                                    "value": {"@call": "sumBy", "args": {"items": {"@path": "/server/tasks"}, "field": "hours"}},
                                },
                                {
                                    "id": "tasksList",
                                    "component": "List",
                                    "children": {"componentId": "taskItem", "path": "/server/tasks"},
                                },
                                {
                                    "id": "taskItem",
                                    "component": "Text",
                                    "text": {"@path": "title"},
                                },
                            ],
                            "dataModel": {
                                "server": {
                                    "tasks": [
                                        {"id": "t1", "title": "API авторизации (Анна, 16ч)", "hours": 16},
                                        {"id": "t2", "title": "Интеграция платежей (Борис, 24ч)", "hours": 24},
                                        {"id": "t3", "title": "UI таблицы (Виктор, 14ч)", "hours": 14},
                                        {"id": "t4", "title": "Нагрузочные тесты (Дарья, 12ч)", "hours": 12},
                                    ]
                                }
                            },
                        },
                    }
                ],
            }

        if domain == "travel":
            return {
                "summary": "Собран экран подбора перелётов по A2UI 1.0 с датой вылета, кнопкой поиска и списком вариантов.",
                "citations": citations,
                "messages": [
                    {
                        "version": "1.0",
                        "createSurface": {
                            "surfaceId": "flights",
                            "catalogId": catalog_id,
                            "dataModel": {
                                "user": {"date": "2027-01-15"},
                                "server": {"offers": []},
                            },
                        },
                    },
                    {
                        "version": "1.0",
                        "updateComponents": {
                            "surfaceId": "flights",
                            "components": [
                                {"id": "root", "component": "Column", "children": ["dateInput", "searchBtn", "offersList"]},
                                {
                                    "id": "dateInput",
                                    "component": "DateTimeInput",
                                    "label": "Дата вылета",
                                    "enableDate": True,
                                    "value": {"@path": "/user/date"},
                                },
                                {
                                    "id": "searchBtn",
                                    "component": "Button",
                                    "child": "searchLabel",
                                    "action": {
                                        "event": {
                                            "name": "search_flights",
                                            "context": {"date": {"@path": "/user/date"}},
                                        }
                                    },
                                },
                                {"id": "searchLabel", "component": "Text", "text": "Найти варианты"},
                                {
                                    "id": "offersList",
                                    "component": "List",
                                    "children": {"path": "/server/offers", "componentId": "offerRow"},
                                },
                                {"id": "offerRow", "component": "Text", "text": {"@path": "title"}},
                            ],
                        },
                    },
                ],
            }

        return {
            "summary": f"Создан универсальный интерактивный интерфейс A2UI 1.0 для задачи: {query[:80]}",
            "citations": citations,
            "messages": [
                {
                    "version": "1.0",
                    "createSurface": {
                        "surfaceId": "workspace",
                        "catalogId": catalog_id,
                        "components": [
                            {"id": "root", "component": "Column", "children": ["heading", "itemsList"]},
                            {"id": "heading", "component": "Text", "text": f"Рабочий экран: {query[:60]}"},
                            {"id": "itemsList", "component": "List", "children": {"componentId": "itemRow", "path": "/items"}},
                            {"id": "itemRow", "component": "Text", "text": {"@path": "label"}},
                        ],
                        "dataModel": {
                            "items": [
                                {"id": "1", "label": "Вариант A — базовый"},
                                {"id": "2", "label": "Вариант B — расширенный"},
                            ]
                        },
                    },
                }
            ],
        }


def first_stream_message(content: str):
    """Read only the first complete object in a leading messages array."""
    match = re.match(r'^\s*\{\s*"messages"\s*:\s*\[\s*', content)
    if not match:
        return None
    try:
        message, end = json.JSONDecoder().raw_decode(content, match.end())
    except json.JSONDecodeError:
        return None
    if isinstance(message, dict) and content[end:].lstrip().startswith((",", "]")):
        return message
    return None


class AIStarLLMClient:
    """OpenAI-compatible client targeting DeepSeek via AI STAR."""

    def __init__(self, settings: AISettings) -> None:
        if not settings.ai_star_api_key:
            raise ValueError("AI_STAR_API_KEY is required when LLM_PROVIDER=aistar.")
        self.model = settings.ai_star_model
        self.client = AsyncOpenAI(
            base_url=settings.ai_star_base_url,
            api_key=settings.ai_star_api_key,
            timeout=settings.llm_call_timeout_seconds,
            max_retries=0,
        )

    async def complete_json(
        self,
        role: str,
        system_prompt: str,
        user_prompt: str,
        max_tokens: int = 1500,
        on_message=None,
    ) -> tuple[dict[str, Any], dict[str, int]]:
        streaming = on_message is not None
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.0,
            max_tokens=max_tokens,
            **({"stream": True, "stream_options": {"include_usage": True}} if streaming else {}),
        )
        if streaming:
            content, finish, usage_obj = "", None, None
            first_message_sent = False
            async with response:
                async for chunk in response:
                    if chunk.usage is not None:
                        usage_obj = chunk.usage
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    finish = choice.finish_reason or finish
                    content += choice.delta.content or ""
                    if not first_message_sent:
                        message = first_stream_message(content)
                        if message is not None:
                            on_message(message)
                            first_message_sent = True
        else:
            choice = response.choices[0]
            content = choice.message.content or "{}"
            finish = choice.finish_reason
            usage_obj = response.usage
        in_tok = int(getattr(usage_obj, "prompt_tokens", 0) or 0)
        out_tok = int(getattr(usage_obj, "completion_tokens", 0) or 0)
        details = getattr(usage_obj, "completion_tokens_details", None)
        reasoning_tok = int(getattr(details, "reasoning_tokens", 0) or 0) if details else 0

        usage_dict = {
            "input_tokens": in_tok,
            "output_tokens": out_tok,
            "reasoning_tokens": reasoning_tok,
        }

        try:
            parsed = _extract_json_object(content)
        except json.JSONDecodeError as exc:
            hint = " Return complete compact JSON. Keep the primary interaction and bindings, remove repetition and optional detail." if finish == "length" else ""
            raise LLMOutputParseError(
                f"Malformed JSON from {role} (finish_reason={finish}, out_tokens={out_tok}, reasoning={reasoning_tok}): {exc.msg}.{hint}",
                usage=usage_dict,
            ) from exc

        return parsed, usage_dict


def create_llm_client(settings: AISettings) -> BaseLLMClient:
    """Factory returning MockLLMClient or AIStarLLMClient based on settings."""
    if settings.llm_provider == "aistar":
        return AIStarLLMClient(settings)
    return MockLLMClient()
