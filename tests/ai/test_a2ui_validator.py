"""Tests for A2UI 1.0 validator: JSON Schema, surface lifecycle, actions, XSS, and citations."""

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from ai_engine.schemas import SourceRef


def test_validator_accepts_valid_a2ui_1_0_and_strips_hallucinated_citation() -> None:
    catalog = get_catalog()
    validator = A2UIValidator(catalog)
    sources = [
        SourceRef(
            source_id="event_budget_guide#c1",
            doc_id="event_budget_guide",
            title="Методичка",
            section="Резерв",
            excerpt="Резерв 10-15%",
            relevance=0.8,
        )
    ]
    payload = {
        "summary": "Смета<script>alert(1)</script> готова",
        "citations": [
            {"source_id": "event_budget_guide#c1", "note": "ok"},
            {"source_id": "fake_doc#c99", "note": "hallucinated"},
        ],
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "budget",
                    "catalogId": catalog.catalog_id,
                    "components": [
                        {"id": "root", "component": "Column", "children": ["total"]},
                        {"id": "total", "component": "Text", "text": "Итого"},
                    ],
                    "dataModel": {"total": 1000},
                },
            }
        ],
    }
    res = validator.validate(payload, grounded_sources=sources)
    assert res.valid is True, res.errors
    assert res.verified_source_ids == ["event_budget_guide#c1"]
    assert "<script>" not in res.sanitized_spec["summary"]


def test_validator_blocks_unknown_component_and_disallowed_action() -> None:
    catalog = get_catalog()
    validator = A2UIValidator(catalog)
    payload = {
        "summary": "Bad UI",
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "bad",
                    "catalogId": catalog.catalog_id,
                    "components": [
                        {"id": "root", "component": "Column", "children": ["x1", "s1", "b1"]},
                        {"id": "x1", "component": "RawHtmlIframe", "src": "https://evil.example"},
                        {"id": "s1", "component": "Slider", "label": "Broken", "step": 10},
                        {"id": "m1", "component": "Metric", "label": "Sum", "value": 123},
                        {"id": "sel1", "component": "Select", "label": "Choice", "value": {"@path": "/a"}, "options": ["x"]},
                        {
                            "id": "b1",
                            "component": "Button",
                            "child": "b1lbl",
                            "action": {"event": {"name": "delete_all_users"}},
                        },
                        {"id": "b1lbl", "component": "Text", "text": "Hack"},
                    ],
                },
            }
        ],
    }
    res = validator.validate(payload, grounded_sources=[])
    assert res.valid is False
    assert any("RawHtmlIframe" in e for e in res.errors)
    assert any("Slider" in e for e in res.errors)
    assert any("Metric" in e and "_WrappedReferencingError" not in e for e in res.errors)
    assert any("Select" in e and "_WrappedReferencingError" not in e for e in res.errors)
    assert any("delete_all_users" in e for e in res.errors)


def test_nested_function_dispatch_checks_arguments_and_preserves_safe_logs(caplog):
    import logging

    catalog = get_catalog()
    validator = A2UIValidator(catalog)
    args = {"items": {"@path": "/user/items"}, "field": "quantity"}
    nested = {"@call": "sumBy", "args": args}
    text = {"@call": "formatNumber", "args": {"value": nested}}
    surface = {
        "surfaceId": "main",
        "catalogId": catalog.catalog_id,
        "components": [{"id": "root", "component": "Text", "text": text}],
    }
    payload = {"messages": [{"version": "1.0", "createSurface": surface}]}
    assert validator.validate(payload, []).valid
    with caplog.at_level(logging.INFO, logger="forma"):
        for bad in [
            {"@call": "unsupported", "args": args},
            {"@call": "sumBy", "args": {"items": []}},
            {"@call": "sumBy", "args": {**args, "field": "private value"}},
            {"@call": "sumBy", "args": args, "unexpected": True},
            {"@call": "@index", "args": {"offset": "private value"}},
        ]:
            text["args"]["value"] = bad
            assert not validator.validate(payload, [], trace_id="trial").valid
    assert "trace_id=trial" in caplog.text
    assert "private value" not in caplog.text


def test_graph_checks_final_surface_across_messages_and_defers_partial_edits():
    catalog = get_catalog()
    validator = A2UIValidator(catalog)
    root = {"id": "root", "component": "Column", "children": ["label"]}
    surface = {"surfaceId": "main", "catalogId": catalog.catalog_id, "components": [root]}
    create = {"version": "1.0", "createSurface": surface}
    label = {"id": "label", "component": "Text", "text": "OK"}
    update = {"version": "1.0", "updateComponents": {"surfaceId": "main", "components": [label]}}
    assert not validator.validate({"messages": [create]}, []).valid
    assert validator.validate({"messages": [create, update]}, []).valid
    assert validator.validate({"messages": [update]}, [], {"main"}).valid
    root["children"] = ["root"]
    assert not validator.validate({"messages": [create]}, []).valid
    assert not validator.validate({"messages": [create, update]}, []).valid
