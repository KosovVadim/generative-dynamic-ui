import pytest
from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from ai_engine.surface_repair import normalize_ids, remove_unused_labels
from backend.team_agent import check_candidate


def make(nodes):
    return {"messages": [{"version": "1.0", "createSurface": dict(
        surfaceId="main", catalogId=get_catalog().catalog_id, components=nodes,
        dataModel={"user": {"id": "1-title"}})}]}


def test_repair_updates_only_references():
    raw = make([dict(id="screen", component="Column", children=["1-title", "node_0"]),
                dict(id="1-title", component="Text", text="1-title"),
                dict(id="node_0", component="Text", text="ok")])
    result = normalize_ids(raw)
    assert not check_candidate({}, result["messages"])
    surface = result["messages"][0]["createSurface"]
    root, title, other = surface["components"]
    assert root["id"] == "root" and root["children"] == [title["id"], other["id"]]
    assert title["id"] != other["id"]
    assert title["text"] == surface["dataModel"]["user"]["id"] == "1-title"
    assert raw["messages"][0]["createSurface"]["components"][0]["id"] == "screen"


@pytest.mark.parametrize("ids", [("a", "b"), ("a", "a"), ("root", "constructor")])
def test_ambiguous_or_reserved_ids_left_for_validator(ids):
    raw = make([dict(id=k, component="Text", text=k) for k in ids])
    assert normalize_ids(raw) is raw


def test_only_safe_unused_static_label_is_removable():
    validator = A2UIValidator(get_catalog())
    raw = make([dict(id="root", component="Column", children=["input"]),
                dict(id="input", component="Text", text="ok"),
                dict(id="unused", component="Text", text="extra")])
    errors = validator.validate(raw, []).errors
    result = remove_unused_labels(raw, errors)
    assert result and not check_candidate({}, result["messages"])
    raw["messages"][0]["createSurface"]["components"][-1] = dict(
        id="unused", component="CheckBox", label="ok", value=True)
    assert remove_unused_labels(raw, errors) is None


def test_cycle_and_missing_child_are_still_rejected():
    for target in ("loop", "root"):
        raw = make([dict(id="loop", component="Column", children=[target])])
        assert not A2UIValidator(get_catalog()).validate(normalize_ids(raw), []).valid


def test_protocol_defaults_and_shape_repair_do_not_override_explicit_catalog():
    from ai_engine.surface_repair import prepare_new_surface

    catalog = get_catalog()
    payload = {"messages": [{"createSurface": {"components": [
        {"id": "page", "component": "Card", "children": ["1-number"]},
        {"id": "1-number", "component": "Metric", "label": "Всего", "value": 20}
    ]}}]}
    ready = prepare_new_surface(payload, catalog.catalog_id)
    assert not check_candidate({}, ready["messages"])
    payload["messages"][0]["createSurface"]["catalogId"] = "other"
    bad = prepare_new_surface(payload, catalog.catalog_id)
    assert not A2UIValidator(catalog).validate(bad, []).valid
