import pytest

from ai_engine.prompts.ui_generator import UI_GENERATOR_SYSTEM_PROMPT, build_ui_system_prompt


@pytest.mark.parametrize(("domain", "expected"), [
    ("personal_budget", "Reallocate money"),
    ("travel budget", "Divide six nights"),
    ("travel/flights", "Choose a flight"),
    ("flight", "Choose a flight"),
    ("team assignment", "Assign work"),
    ("math", "Practice one problem"),
    ("comparison", "fresh approval"),
])
def test_one_fixed_example(domain, expected):
    prompt = build_ui_system_prompt(domain + " UntrustedMarker")
    assert prompt.startswith(UI_GENERATOR_SYSTEM_PROMPT)
    assert prompt.count("Illustration only.") == 1
    assert expected in prompt.removeprefix(UI_GENERATOR_SYSTEM_PROMPT)
    assert "UntrustedMarker" not in prompt


@pytest.mark.parametrize("domain", ["custom", "workload comparison", "flight comparison"])
def test_no_example_for_unknown_or_ambiguous_domain(domain):
    assert build_ui_system_prompt(domain) == UI_GENERATOR_SYSTEM_PROMPT
