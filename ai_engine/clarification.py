"""Carry required inputs across turns before generating a canvas."""

from ai_engine.schemas import AgentRequest, AnalysisResult, ClarificationState
from ai_engine.security import sanitize_text
from shared.clarification import Clarification

FIELD_QUESTIONS = {
    "period": "На какие даты или на какой период планируете?",
    "interests": "Какие занятия или форматы отдыха вам интересны?",
    "budget": "На какой примерный бюджет ориентироваться?",
    "rental_date": "На какую дату нужна аренда?",
}


def continue_analysis(request: AgentRequest, analysis: AnalysisResult) -> AnalysisResult:
    previous = request.clarification_state if analysis.continues_task else None
    web_query = analysis.web_query
    if previous and "web_query" not in analysis.model_fields_set:
        web_query = previous.web_query
    parameters = dict(previous.parameters) if previous else {}
    parameters.update(analysis.parameters)
    pending = previous.missing_fields if previous else []
    deferred = (previous.deferred_fields if previous else []) + analysis.deferred_fields

    def unknown(key: str) -> bool:
        value = parameters.get(key)
        return value is None or value in ([], {}) or (isinstance(value, str) and not value.strip())

    unresolved = [key for key in dict.fromkeys(pending + analysis.missing_fields) if key.strip() and unknown(key)]
    resolved = set(analysis.resolved_fields) - set(analysis.missing_fields)
    deferred = [key for key in dict.fromkeys(deferred) if key.strip() and unknown(key) and key not in resolved]
    missing = [key for key in unresolved if key not in resolved and key not in deferred]
    return analysis.model_copy(update={
        "parameters": parameters,
        "constraints": analysis.constraints if not previous or "constraints" in analysis.model_fields_set
        else previous.constraints,
        "missing_fields": missing,
        "deferred_fields": deferred,
        "web_query": web_query,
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
        if not question or len(analysis.missing_fields) > 1:
            question = FIELD_QUESTIONS.get(field, question)
        if not question:
            label = sanitize_text(field).strip().replace("_", " ")[:120]
            question = f"Уточните, пожалуйста: {label}?" if label else "Какое значение нужно использовать?"
    elif not question:
        question = "Какие детали нужно учесть перед тем, как продолжить?"
    if not plan:
        plan = last_question.plan if last_question else "Учту ваш ответ и подготовлю следующий шаг."

    return Clarification(plan=plan, question=question), ClarificationState(
        goal=previous.goal if previous else request.query,
        intent=analysis.intent,
        parameters=analysis.parameters,
        constraints=analysis.constraints,
        missing_fields=analysis.missing_fields,
        deferred_fields=analysis.deferred_fields,
        web_query=analysis.web_query,
    )
