import pytest

from ai_engine.prompts.ui_generator import UI_GENERATOR_SYSTEM_PROMPT, build_ui_system_prompt


@pytest.mark.parametrize(("domain", "failure", "expected"), [
    ("personal_budget", "reserved for rent", "Reallocate money"),
    ("travel budget", "wrong stop", "Divide six nights"),
    ("travel/flights", "a day early", "Choose a flight"),
    ("flight", "a day early", "Choose a flight"),
    ("team assignment", "static copy", "Assign work"),
    ("math", "instant solution", "Practice one problem"),
    ("comparison", "12000 increase", "fresh approval"),
])
def test_one_matching_pair(domain, failure, expected):
    prompt = build_ui_system_prompt(domain + " UntrustedMarker")
    assert prompt.startswith(UI_GENERATOR_SYSTEM_PROMPT)
    assert prompt.count("Illustration only.") == 1
    assert prompt.count("\nPitfall: ") == prompt.count("\nBetter: ") == 1
    pitfall, example = prompt.split("\nPitfall: ")[1].split("\nBetter: ")
    assert failure in pitfall
    assert expected in example
    assert "UntrustedMarker" not in prompt


@pytest.mark.parametrize("domain", ["custom", "workload comparison", "flight comparison"])
def test_no_example_for_unknown_or_ambiguous_domain(domain):
    assert build_ui_system_prompt(domain) == UI_GENERATOR_SYSTEM_PROMPT


def test_prompt_only_advertises_dispatched_button_events():
    from ai_engine.catalog import A2UICatalog, get_catalog

    catalog = A2UICatalog(get_catalog().raw)
    prompt = catalog.to_compact_prompt_spec()
    assert '"name":"search_flights"' in prompt
    assert '"date":{"@path":"/user/date"}' in prompt
    for event in catalog.allowed_actions - {"search_flights"}:
        assert event not in prompt
    assert "search_flights" not in catalog.to_compact_prompt_spec({"Text"})
    catalog.allowed_actions.clear()
    assert "search_flights" not in catalog.to_compact_prompt_spec()


def test_composition_examples_roundtrip():
    import json
    from pathlib import Path

    from ai_engine.a2ui_validator import A2UIValidator
    from ai_engine.catalog import get_catalog
    from ai_engine.context_builder import build_ui_generator_user_message
    from ai_engine.schemas import AgentRequest, AnalysisResult
    from backend.canvas import apply_messages

    catalog = get_catalog()
    examples = json.loads((Path(__file__).parents[2] / "frontend/lib/demo/examples.json").read_text())
    for example in examples.values():
        messages = example["messages"]
        messages[0]["createSurface"]["catalogId"] = catalog.catalog_id
        result = A2UIValidator(catalog).validate({"messages": messages}, grounded_sources=[])
        assert result.valid, result.errors
        apply_messages({}, result.sanitized_spec["messages"])

    for domain in ("travel", "unfamiliar", "education"):
        spec = build_ui_generator_user_message(
            AgentRequest(session_id="test", query="Собери мини-сервис"), AnalysisResult(domain=domain, intent="plan"),
            catalog, [], {}, 20000,
        )
        assert "Layout:" in spec and "Typography:" in spec
        assert "collectionLabel(" in spec and "ItemGallery:" in spec
        assert "- EditableDataGrid:" in spec and "- NumberInput:" in spec
