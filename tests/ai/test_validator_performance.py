"""Performance benchmark and semantic/graph regression tests for A2UIValidator."""

import time

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog


def test_validator_nested_calls_performance_under_100ms() -> None:
    cat = get_catalog()
    val = A2UIValidator(cat)
    payload = {
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "main",
                    "catalogId": cat.catalog_id,
                    "components": [
                        {"id": "root", "component": "Column", "children": ["p", "t"]},
                        {
                            "id": "p",
                            "component": "ProgressBar",
                            "label": "Готово",
                            "value": {
                                "@call": "countItems",
                                "args": {
                                    "items": {
                                        "@call": "filterRows",
                                        "args": {
                                            "items": {"@path": "/items"},
                                            "field": "done",
                                            "op": "equals",
                                            "value": True,
                                        },
                                    }
                                },
                            },
                            "max": {"@call": "countItems", "args": {"items": {"@path": "/items"}}},
                        },
                        {
                            "id": "t",
                            "component": "Text",
                            "text": {
                                "@call": "chooseText",
                                "args": {
                                    "condition": {
                                        "@call": "greaterThan",
                                        "args": {
                                            "left": {
                                                "@call": "sumBy",
                                                "args": {"items": {"@path": "/items"}, "field": "price"},
                                            },
                                            "right": {"@path": "/limit"},
                                        },
                                    },
                                    "whenTrue": {
                                        "@call": "formatCurrency",
                                        "args": {
                                            "value": {
                                                "@call": "sumBy",
                                                "args": {"items": {"@path": "/items"}, "field": "price"},
                                            },
                                            "currency": "RUB",
                                        },
                                    },
                                    "whenFalse": "OK",
                                },
                            },
                        },
                    ],
                    "dataModel": {"limit": 1000, "items": [{"id": "1", "done": True, "price": 500}]},
                },
            }
        ]
    }
    # Warm up compiled validators
    res0 = val.validate(payload, [])
    assert res0.valid is True, res0.errors

    t0 = time.perf_counter()
    res = val.validate(payload, [])
    elapsed = time.perf_counter() - t0
    assert res.valid is True
    assert elapsed < 0.1, f"Expected <0.1s, took {elapsed:.4f}s"


def test_validator_root_id_normalization_and_rejection() -> None:
    cat = get_catalog()
    val = A2UIValidator(cat)

    ok_payload = {
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "main",
                    "catalogId": cat.catalog_id,
                    "rootId": "root",
                    "components": [
                        {"id": "root", "component": "Column", "children": ["t"]},
                        {"id": "t", "component": "Text", "text": "Hi"},
                    ],
                },
            }
        ]
    }
    res_ok = val.validate(ok_payload, [])
    assert res_ok.valid is True, res_ok.errors
    assert "rootId" not in res_ok.sanitized_spec["messages"][0]["createSurface"]

    bad_payload = {
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "main",
                    "catalogId": cat.catalog_id,
                    "rootId": "custom_root",
                    "components": [
                        {"id": "custom_root", "component": "Column", "children": ["t"]},
                        {"id": "t", "component": "Text", "text": "Hi"},
                    ],
                },
            }
        ]
    }
    res_bad = val.validate(bad_payload, [])
    assert res_bad.valid is False
    assert any("rootId" in e for e in res_bad.errors)


def test_validator_rejects_disconnected_filter_and_missing_initial_value() -> None:
    cat = get_catalog()
    val = A2UIValidator(cat)

    disconnected = {
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "main",
                    "catalogId": cat.catalog_id,
                    "components": [
                        {"id": "root", "component": "Column", "children": ["sl", "tbl"]},
                        {"id": "sl", "component": "Slider", "label": "Порог", "min": 0, "max": 1000, "value": {"@path": "/threshold"}},
                        {
                            "id": "tbl",
                            "component": "Table",
                            "columns": [{"key": "name", "label": "Тариф"}],
                            "rows": {"@path": "/rows"},
                        },
                    ],
                    "dataModel": {"threshold": 600, "rows": [{"id": "1", "name": "Базовый"}]},
                },
            }
        ]
    }
    res = val.validate(disconnected, [])
    assert res.valid is False
    assert any("not connected" in e for e in res.errors)

    missing_init = {
        "messages": [
            {
                "version": "1.0",
                "createSurface": {
                    "surfaceId": "main",
                    "catalogId": cat.catalog_id,
                    "components": [
                        {"id": "root", "component": "Column", "children": ["inp"]},
                        {"id": "inp", "component": "TextField", "label": "Город", "value": {"@path": "/city"}},
                    ],
                    "dataModel": {},
                },
            }
        ]
    }
    res2 = val.validate(missing_init, [])
    assert res2.valid is False
    assert any("missing initial value" in e for e in res2.errors)
