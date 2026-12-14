import pytest

from ai_engine import workspace
from ai_engine.agent_loop import run_agent_loop
from ai_engine.catalog import get_catalog
from ai_engine.schemas import AgentRequest
from backend.canvas import apply_messages

EXAMPLES = {
    "matrix": dict(columns=[dict(label=k, kind=k) for k in ("resource", "start", "end", "boolean")],
                   rows=[["A", "18:00", "19:00", "false"], ["B", "18:30", "20:00", "true"]], guide="Edit"),
    "curate": dict(title="Выставки", unit="Зал", currency="₽", views=["covers", "map", "gallery", "editor"],
                   sections=[dict(label=name, reason="Коллекция", location=dict(lat=48., lon=16., article=name),
                                  options=[dict(title="Зал", description="Скульптура", category="Классика",
                                                selected=True, price=None, article=None)]) for name in ("Vienna", "Linz")],
                   guide="Выберите зал")
}


EXAMPLES["calculation"] = dict(unit="кг", limit=100, lines=[
    dict(label="Пакеты", quantity=5, unit="шт", value=2)], guide="Измени количество")
EXAMPLES["spatial"] = EXAMPLES["curate"]


@pytest.mark.parametrize("domain", EXAMPLES)
async def test_compact_loop(domain):
    class Client:
        supports_schema = True
        supports_preview = True

        async def complete_json(self, role, **kwargs):
            if role == "analyst":
                assert "curate" in kwargs["system_prompt"]
                return dict(domain="budget" if domain == "calculation" else "custom", interaction=domain, intent="test"), {}
            assert kwargs["response_schema"]["title"] == workspace.TYPES[domain].__name__
            return EXAMPLES[domain], {}

    req = AgentRequest(session_id="test", query="Подготовь инструмент")
    events = [e async for e in run_agent_loop(req, llm_client=Client())]
    specs = [e.payload for e in events if e.type == "a2ui_spec"]
    assert specs, events
    canvas = apply_messages({}, specs[0]["messages"])
    state = canvas["state"]
    if domain == "calculation":
        assert state["fixed"]["columns"][3]["limit"] == 100
        assert state["user"]["records"][0]["c1"] == 5
    elif domain == "matrix":
        assert state["user"]["records"][0]["c3"] is False
        assert state["fixed"]["columns"][0]["intervalRole"] == "resource"
    else:
        assert state["fixed"]["markers"][0]["id"] == state["user"]["selection"]
    data = dict(EXAMPLES[domain])
    key = {"matrix": "rows", "calculation": "lines"}.get(domain, "sections")
    data[key] = [data[key][0], {}]
    frame = workspace.preview(workspace.TYPES[domain], data, get_catalog().catalog_id)
    apply_messages({}, [frame])


def test_disable_compact(monkeypatch):
    monkeypatch.setenv("FORMA_COMPACT_PLANS", "0")
    assert not workspace.enabled()

def test_locations_required():
    with pytest.raises(ValueError):
        workspace.Spatial.model_validate(dict(EXAMPLES["curate"], sections=[
            dict(EXAMPLES["curate"]["sections"][0], location=None)]))
