"""Carry required inputs across turns before generating a canvas."""

import re

from ai_engine.schemas import AgentRequest, AnalysisResult, ClarificationState
from ai_engine.security import sanitize_text
from shared.clarification import Clarification

WEB_PLAN_REQUEST = re.compile(
    r"\b(?:спланируй(?:те)?|спланировать)\b"
    r"|\b(?:состав\w*|сдела\w*|подготов\w*|предлож\w*)\b.{0,45}\b(?:план|маршрут|расписание)\b"
    r"|\b(?:make|create|build|draft)\b.{0,45}\b(?:plan|itinerary|schedule)\b",
    re.IGNORECASE | re.DOTALL,
)


LOCAL_EVENTS_REQUEST = re.compile(
    r"\b(?:найд\w*|поищ\w*|актуальн\w*|афиш\w*)\b", re.IGNORECASE,
)
LOCAL_LEISURE = re.compile(r"\b(?:отдых\w*|заняти\w*|мероприяти\w*|событи\w*|афиш\w*)\b", re.IGNORECASE)
RU_DATE = re.compile(
    r"\b(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)"
    r"(?:\s+20\d{2})?\b",
    re.IGNORECASE,
)

BUDGET_QUESTION = re.compile(r"\b(?:бюджет\w*|стоимост\w*|лимит\w*|сумм\w*|budget)\b", re.IGNORECASE)
INTERESTS_QUESTION = re.compile(
    r"\b(?:интерес\w*|формат\w*|заняти\w*|активност\w*|предпочтен\w*|вид\w*\s+отдых\w*|interests)\b",
    re.IGNORECASE,
)
PERIOD_QUESTION = re.compile(r"\b(?:дат\w*|период\w*|когда|срок\w*|числ\w*|dates?|period)\b", re.IGNORECASE)
META_QUESTION = re.compile(r"^\s*(?:а\s+)?(?:что\b|как\b|зачем\b|почему\b|поясни\w*|объясни\w*|уточни\w*)", re.IGNORECASE)
NEW_TASK_COMMAND = re.compile(
    r"^\s*(?:привет\W+)?(?:спланируй\w*|состав\w*|сдела\w*|созда\w*|постро\w*|собер\w*|напиш\w*|разработа\w*|покаж\w*|подбер\w*|найд\w*)\b",
    re.IGNORECASE,
)
FLEXIBLE_REPLY = {
    "реши за меня",
    "не знаю", "бюджет не знаю", "пока не знаю", "пропустить", "не определился", "не определилась",
    "сложно сказать", "затрудняюсь ответить",
}
UNLIMITED_REPLY = {
    "неограниченный", "не ограничен", "без ограничений", "без лимита", "любой", "любой бюджет",
    "не важно", "неважно", "без разницы", "всё равно", "все равно",
}
ANY_PREFERENCE_REPLY = {
    "любые", "любой", "любое", "всё равно", "все равно", "без разницы",
    "на твоё усмотрение", "на твое усмотрение", "на ваше усмотрение", "предложи сам",
}
MONEY_REPLY = re.compile(
    r"^(?:до|около|примерно|в пределах|максимум|не более|не больше|~)?\s*\d[\d\s.,]*(?:к|k|тыс\.?|тысяч\w*|₽|руб\.?|рублей|р\.?|eur|usd|\$|€)?$",
    re.IGNORECASE,
)
CITY_IN_TEXT = re.compile(
    r"\b(?:в|во|для|по)\s+([А-ЯЁ][а-яё]{2,}(?:-[А-ЯЁ]?[а-яё]{2,})?)\b"
)
EXPLICIT_YEAR = re.compile(r"\b20\d{2}\b")
STALE_PAST_YEAR_ISO = re.compile(r"\b202[0-5]-(\d{2}-\d{2})\b")
STALE_PAST_YEAR_TEXT = re.compile(r"(?<=\s)202[0-5]\b|\b202[0-5](?=\s)")
FLIGHT_REQUEST = re.compile(
    r"\b(?:пол[её]т\w*|перел[её]т\w*|авиабилет\w*|авиарейс\w*|рейс\w*|лететь|улететь|вылет\w*|flights?)\b",
    re.IGNORECASE,
)
DEMO_FLIGHTS = re.compile(
    r"демо[ -]?(?:каталог|стенд)\w*|учебн\w+\s+каталог\w*|demo flight catalog",
    re.IGNORECASE,
)
RU_MONTHS = {
    "января": 1, "февраля": 2, "марта": 3, "апреля": 4, "мая": 5, "июня": 6,
    "июля": 7, "августа": 8, "сентября": 9, "октября": 10, "ноября": 11, "декабря": 12,
}
YEAR_KEYS = {"year", "travel_year", "trip_year", "год"}
CITY_ALIASES = ("city", "destination", "location", "town", "place", "город", "направление", "место")

FIELD_QUESTIONS = {
    "period": "На какие даты или на какой период планируете?",
    "interests": "Какие занятия или форматы отдыха вам интересны?",
    "budget": "На какой примерный бюджет ориентироваться?",
    "rental_date": "На какую дату нужна аренда?",
}

INTEREST_KEYS = {
    "interests", "activity", "activities", "activity preferences", "activity type",
    "leisure type", "leisure format", "format", "preferences",
    "интересы", "формат", "формат отдыха", "занятия", "предпочтения", "активности",
}
BUDGET_WORDS = {"budget", "бюджет", "лимит", "стоимость", "сумма"}
BUDGET_MODIFIERS = {
    "rough", "approximate", "estimated", "total", "overall", "max", "maximum", "limit",
    "per", "person", "rub", "rubles", "примерный", "общий", "максимальный", "ориентировочный",
}


def field_key(key: str) -> str:
    label = " ".join(re.sub(r"[_-]", " ", key.casefold()).split())
    core = set(label.split()) - BUDGET_MODIFIERS
    if core and core <= BUDGET_WORDS:
        return "budget"
    if label in INTEREST_KEYS:
        return "interests"
    if label in {"city", "город"}:
        return "city"
    return key


def extract_city(parameters: dict, text: str = "") -> str | None:
    for alias in CITY_ALIASES:
        value = parameters.get(alias)
        if isinstance(value, str) and len(value.strip()) <= 48 and re.fullmatch(
            r"[А-Яа-яЁё]+(?:[ -][А-Яа-яЁё]+){0,3}", value.strip()
        ):
            return value.strip()
    if text:
        stopwords = {"Январе", "Феврале", "Марте", "Апреле", "Мае", "Июне", "Июле", "Августе", "Сентябре", "Октябре", "Ноябре", "Декабре"}
        for match in CITY_IN_TEXT.finditer(text):
            candidate = match.group(1)
            if candidate not in stopwords:
                return candidate
    return None


def _inferred_question_field(question: str) -> str | None:
    if BUDGET_QUESTION.search(question):
        return "budget"
    if INTERESTS_QUESTION.search(question):
        return "interests"
    if PERIOD_QUESTION.search(question):
        return "period"
    return None


def _is_direct_field_reply(raw_query: str, reply: str) -> bool:
    cleaned = raw_query.strip()
    if not cleaned or len(cleaned) > 160 or "?" in cleaned:
        return False
    if META_QUESTION.search(cleaned) or NEW_TASK_COMMAND.search(cleaned):
        return False
    return bool(reply)


def _parse_iso_depart_date(parameters: dict, fallback_text: str) -> str | None:
    for key in ("depart_date", "date_start", "start_date", "travel_dates", "period", "dates", "date"):
        val = parameters.get(key)
        if not isinstance(val, str) or not val.strip():
            continue
        iso = re.search(r"\b(20\d{2}-\d{2}-\d{2})\b", val)
        if iso:
            return iso.group(1)
        m = re.search(
            r"\b(\d{1,2})(?:\s*[-–—]\s*\d{1,2})?\s+(января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+(20\d{2}))?\b",
            val,
            re.IGNORECASE,
        )
        if m:
            day = max(1, min(28 if m.group(2).casefold() == "февраля" else 31, int(m.group(1))))
            month = RU_MONTHS[m.group(2).casefold()]
            year = int(m.group(3)) if m.group(3) else 2026
            return f"{year:04d}-{month:02d}-{day:02d}"
    m = re.search(
        r"\b(\d{1,2})(?:\s*[-–—]\s*\d{1,2})?\s+(января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+(20\d{2}))?\b",
        fallback_text,
        re.IGNORECASE,
    )
    if m:
        day = max(1, min(28 if m.group(2).casefold() == "февраля" else 31, int(m.group(1))))
        month = RU_MONTHS[m.group(2).casefold()]
        year = int(m.group(3)) if m.group(3) else 2026
        return f"{year:04d}-{month:02d}-{day:02d}"
    return None


def continue_analysis(request: AgentRequest, analysis: AnalysisResult) -> AnalysisResult:
    state = request.clarification_state
    prev_q = request.previous_clarification.question if request.previous_clarification else ""
    asked_field = (
        field_key(state.missing_fields[0])
        if state and state.missing_fields
        else (_inferred_question_field(prev_q) if state and prev_q else None)
    )
    asked_budget = asked_field == "budget" or bool(state and not asked_field and BUDGET_QUESTION.search(prev_q))
    reply = " ".join(request.query.strip().casefold().rstrip(".!").split())
    clean_answer = sanitize_text(request.query).strip()

    zero_budget = asked_budget and (
        bool(re.fullmatch(r"0(?:[.,]00?)?(?:\s*(?:₽|руб\.?|рублей|р\.?))?", reply))
        or reply in {"бесплатно", "бесплатные", "без бюджета", "без затрат"}
    )
    flexible_budget = asked_budget and reply in FLEXIBLE_REPLY
    unlimited = asked_budget and reply in UNLIMITED_REPLY
    money_budget = asked_budget and bool(MONEY_REPLY.fullmatch(reply)) and not zero_budget

    asked_interests = asked_field == "interests"
    adj_preference = bool(
        asked_interests and re.fullmatch(
            r"(?:активн|спокойн|пассивн|культурн|спортивн|семейн)(?:ые|ый|ое|ая|о)(?: отдых)?", reply
        )
    )
    preference = bool(
        asked_interests and (
            adj_preference
            or reply in ANY_PREFERENCE_REPLY
            or reply in FLEXIBLE_REPLY
            or _is_direct_field_reply(request.query, reply)
        )
    )
    generic_field_reply = bool(
        state and asked_field and not asked_budget and not asked_interests
        and _is_direct_field_reply(request.query, reply)
    )
    direct_answer = bool(zero_budget or flexible_budget or unlimited or money_budget or preference or generic_field_reply)
    continues = analysis.continues_task or direct_answer
    previous = state if continues else None
    web_query = analysis.web_query
    if previous and ("web_query" not in analysis.model_fields_set or not web_query.strip() and (direct_answer or previous.generate_canvas)):
        web_query = previous.web_query
    parameters = {field_key(key): value for key, value in (previous.parameters.items() if previous else ())}
    parameters.update({field_key(key): value for key, value in analysis.parameters.items()})

    def unknown(key: str) -> bool:
        value = parameters.get(key)
        return value is None or value in ([], {}) or (isinstance(value, str) and not value.strip())

    pending = [field_key(key) for key in previous.missing_fields] if previous else []
    deferred = [field_key(key) for key in (previous.deferred_fields if previous else []) + analysis.deferred_fields]
    explicitly_resolved: set[str] = set()

    if unlimited:
        parameters["budget"] = "без ограничений"
        explicitly_resolved.add("budget")
    elif zero_budget:
        parameters["budget"] = 0
        explicitly_resolved.add("budget")
    elif flexible_budget:
        parameters.pop("budget", None)
        deferred.append("budget")
    elif money_budget and unknown("budget"):
        parameters["budget"] = clean_answer
        explicitly_resolved.add("budget")

    if asked_interests and preference:
        if reply in FLEXIBLE_REPLY:
            if unknown("interests"):
                deferred.append("interests")
        elif unknown("interests") or reply in ANY_PREFERENCE_REPLY or adj_preference:
            parameters["interests"] = [reply] if adj_preference else [clean_answer]
            explicitly_resolved.add("interests")
        else:
            explicitly_resolved.add("interests")

    current_missing = [field_key(key) for key in analysis.missing_fields]
    if not current_missing and analysis.clarification and BUDGET_QUESTION.search(analysis.clarification.question):
        current_missing = ["budget"]
    analyst_resolved = {field_key(key) for key in analysis.resolved_fields} - set(current_missing)

    if (
        continues and previous and asked_field and unknown(asked_field)
        and asked_field not in deferred and asked_field not in analyst_resolved
    ):
        if reply in FLEXIBLE_REPLY:
            deferred.append(asked_field)
        elif _is_direct_field_reply(request.query, reply):
            parameters[asked_field] = [clean_answer] if asked_field == "interests" else clean_answer
            explicitly_resolved.add(asked_field)

    unresolved = [key for key in dict.fromkeys(pending + current_missing) if key.strip() and unknown(key)]
    resolved = analyst_resolved | explicitly_resolved
    deferred = [key for key in dict.fromkeys(deferred) if key.strip() and unknown(key) and key not in resolved]
    missing = [key for key in unresolved if key not in resolved and key not in deferred]
    goal = previous.goal if previous else request.query
    clarification = analysis.clarification
    has_month_or_period = bool(
        RU_DATE.search(f"{goal} {request.query} {parameters.get('period', '')} {parameters.get('travel_dates', '')}")
    )
    if has_month_or_period and any(k.casefold() in YEAR_KEYS for k in missing):
        missing = [k for k in missing if k.casefold() not in YEAR_KEYS]
        if not missing:
            clarification = None
    user_has_year = bool(EXPLICIT_YEAR.search(f"{goal} {request.query}"))
    if not user_has_year:
        web_query = " ".join(STALE_PAST_YEAR_TEXT.sub("", web_query).split())
        for k in list(parameters):
            val = parameters[k]
            if isinstance(val, str):
                cleaned_val = " ".join(STALE_PAST_YEAR_TEXT.sub("", STALE_PAST_YEAR_ISO.sub(r"\1", val)).split())
                parameters[k] = cleaned_val
    constraints = (
        analysis.constraints if not previous or "constraints" in analysis.model_fields_set
        else previous.constraints
    )
    if not user_has_year and constraints:
        constraints = [
            " ".join(STALE_PAST_YEAR_TEXT.sub("", STALE_PAST_YEAR_ISO.sub(r"\1", item)).split())
            for item in constraints
        ]
    requests_plan = WEB_PLAN_REQUEST.search(goal)
    city = extract_city(parameters, goal)
    if not web_query.strip() and city and requests_plan and LOCAL_EVENTS_REQUEST.search(goal) and LOCAL_LEISURE.search(goal):
        month = RU_DATE.search(goal)
        interests_text = f"{goal} {parameters.get('interests', '')}"
        subject = "активный отдых" if re.search(r"активн\w*", interests_text, re.IGNORECASE) else "мероприятия"
        web_query = " ".join((city, "афиша", subject, month[0] if month else "")).strip()
    generate_canvas = analysis.generate_canvas or bool(
        previous and previous.generate_canvas or web_query and requests_plan
    )
    needs_flights_tool = bool(FLIGHT_REQUEST.search(goal) and DEMO_FLIGHTS.search(goal))
    flight_params = dict(analysis.flight_params)
    if needs_flights_tool and not missing:
        web_query = ""
        generate_canvas = True
        origin = flight_params.get("origin") or parameters.get("origin") or parameters.get("from")
        destination = flight_params.get("destination") or parameters.get("destination") or parameters.get("to")
        depart_date = flight_params.get("depart_date") or _parse_iso_depart_date(parameters, f"{goal} {request.query}")
        raw_pax = flight_params.get("passengers") or parameters.get("passengers")
        pax = 1
        if raw_pax is not None:
            m_pax = re.search(r"\d+", str(raw_pax))
            if m_pax:
                pax = max(1, min(9, int(m_pax.group(0))))
        if origin:
            flight_params["origin"] = str(origin)
        if destination:
            flight_params["destination"] = str(destination)
        if depart_date:
            flight_params["depart_date"] = depart_date
        flight_params["passengers"] = pax
    elif analysis.needs_flights_tool and not web_query and not analysis.rag_queries:
        # A stale analyst decision can still supply public route fields for web search.
        route = [flight_params.get(key) or parameters.get(key) for key in ("origin", "destination")]
        if all(isinstance(city, str) and city.strip() for city in route):
            web_query = " ".join(("авиарейсы", *route))[:400]
            generate_canvas = True
    return analysis.model_copy(update={
        "continues_task": continues,
        "parameters": parameters,
        "generate_canvas": generate_canvas,
        "needs_flights_tool": needs_flights_tool,
        "flight_params": flight_params,
        "constraints": constraints,
        "missing_fields": missing,
        "deferred_fields": deferred,
        "clarification": clarification,
        "web_query": web_query,
        "rag_queries": [] if needs_flights_tool else analysis.rag_queries,
    })


def clarification_for(request: AgentRequest, analysis: AnalysisResult) -> tuple[Clarification, ClarificationState]:
    previous = request.clarification_state if analysis.continues_task else None
    last_question = request.previous_clarification if analysis.continues_task else None
    candidate = analysis.clarification
    plan = sanitize_text(candidate.plan).strip() if candidate else ""
    question = sanitize_text(candidate.question).strip() if candidate else ""
    if analysis.missing_fields:
        field = analysis.missing_fields[0]
        # If the user made progress, an echoed question may still ask for the answered field.
        if previous and last_question and [field] != previous.missing_fields[:1] and question == last_question.question:
            question = ""
        has_budget_key = field == "budget" and re.search(r"\brough[ _-]+budget\b", question, re.IGNORECASE)
        inferred = _inferred_question_field(question) if question else None
        canonical_target = "period" if field in {"date", "dates", "rental_date"} else field
        wrong_topic = bool(
            previous and [field] != previous.missing_fields[:1]
            and inferred and canonical_target in {"budget", "interests", "period"} and inferred != canonical_target
        )
        if not question or (len(analysis.missing_fields) > 1 and not (candidate and candidate.options)) or has_budget_key or wrong_topic:
            question = FIELD_QUESTIONS.get(field, question)
        if field == "budget" and not BUDGET_QUESTION.search(question):
            question = FIELD_QUESTIONS[field]
        if field == "budget":
            if not re.search(r"(?<!\d)0(?!\d)", question):
                question += " Можно указать 0 ₽ для бесплатных вариантов."
            if "не знаю" not in question.casefold():
                question += " Если бюджет пока неизвестен, напишите «не знаю»."
        elif not question:
            question = "Какие детали нужно учесть, чтобы продолжить?"
    elif not question:
        question = "Какие детали нужно учесть перед тем, как продолжить?"
    goal_text = previous.goal if previous else request.query
    if plan and re.search(r"[а-яё]", goal_text, re.IGNORECASE) and not re.search(r"[а-яё]", plan, re.IGNORECASE):
        plan = (
            last_question.plan
            if last_question and re.search(r"[а-яё]", last_question.plan, re.IGNORECASE)
            else "Уточню детали запроса и подготовлю подходящие варианты."
        )
    if not plan:
        plan = last_question.plan if last_question else "Учту ваш ответ и подготовлю следующий шаг."

    options = []
    if candidate and question == sanitize_text(candidate.question).strip():
        seen = {"реши за меня", "свой вариант"}
        for label in candidate.options:
            label = sanitize_text(label).strip()
            if label and label.casefold() not in seen:
                options.append(label)
                seen.add(label.casefold())
    return Clarification(
        plan=plan, question=question, options=options[:3],
        multiple=bool(options and candidate and candidate.multiple),
    ), ClarificationState(
        goal=previous.goal if previous else request.query,
        intent=analysis.intent,
        parameters=analysis.parameters,
        constraints=analysis.constraints,
        missing_fields=analysis.missing_fields,
        deferred_fields=analysis.deferred_fields,
        web_query=analysis.web_query,
        generate_canvas=analysis.generate_canvas,
    )
