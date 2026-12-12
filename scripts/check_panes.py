"""Run with python -m scripts.check_panes against a local production frontend.
Requires Playwright for Python with Chromium installed. No provider or tile requests.
"""

import os

from playwright.sync_api import expect, sync_playwright

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from backend.canvas import apply_messages

cat = get_catalog()


def path(p):
    return {"@path": p}


def call(f, **kw):
    return {"@call": f, "args": kw}


def node(i, c, **kw):
    return {"id": i, "component": c, **kw}


stops = [
    {
        "id": str(i),
        "label": label,
        "nights": nights,
        "position": {"lat": lat, "lon": lon},
    }
    for i, (label, nights, lat, lon) in enumerate(
        [
            ("Прага", 3, 50.08, 14.4),
            ("Вена", 2, 48.2, 16.37),
            ("Будапешт", 1, 47.5, 19.04),
        ]
    )
]
items = path("/user/stops")
total = call("sumBy", items=items, field="nights")


def check(p):
    listing = node("cities", "SortableList", items=items, itemTemplate="stay")
    nodes = [
        node("root", "Row", children=["view", "controls"], align="start"),
        node("view", "Column", children=["map", "selection"], weight=2),
        node("controls", "Column", children=["cities", "total", "warn"], weight=1),
        listing,
        node(
            "stay",
            "NumberInput",
            label=path("label"),
            value=path("nights"),
            min=1,
            step=1,
        ),
        node("total", "Text", text=call("formatNumber", value=total)),
        node(
            "warn",
            "Conditional",
            condition=call("greaterThan", left=total, right=6),
            whenTrue="over",
        ),
        node("over", "Text", text="Больше шести"),
        node("map", "Map", markers=items, selectedId=path("/user/city")),
        node(
            "selection",
            "Text",
            text=call(
                "itemField",
                items=call(
                    "filterRows",
                    items=items,
                    field="id",
                    op="equals",
                    value=path("/user/city"),
                ),
                index=0,
                field="label",
                fallback="—",
            ),
        ),
    ]
    state = {"user": {"stops": stops, "city": "0"}}
    state["fixed"] = {"guide": {"target": "map", "text": "Выбери город на карте"}}
    spec = {
        "surfaceId": "trip",
        "catalogId": cat.catalog_id,
        "components": nodes,
        "dataModel": state,
    }
    result = A2UIValidator(cat).validate(
        {"messages": [{"version": "1.0", "createSurface": spec}]}, grounded_sources=[]
    )
    assert result.valid, result.errors
    apply_messages({}, result.sanitized_spec["messages"])
    canvas = {
        "version": "1.0",
        "surfaceId": "trip",
        "catalogId": cat.catalog_id.split("/subset-")[0],
        "components": {n["id"]: n for n in nodes},
        "state": state,
    }
    tab = {
        "id": "test",
        "title": "Тест",
        "revision": 0,
        "epoch": 0,
        "submitted": True,
        "showGuide": True,
        "draft": "",
        "canvas": canvas,
    }
    p.evaluate(
        "d=>localStorage.setItem('gdu-demo-v1',JSON.stringify(d))",
        {"tabs": {"test": tab}, "open": ["test"], "active": "test"},
    )
    p.reload()
    panes = p.locator(".generated-surface a2ui-basic-row > a2ui-basic-column")
    expect(panes).to_have_count(2)
    expect(p.locator(".map-points button")).to_have_count(3)
    numbers = p.locator("input[type=number]")
    warning = p.get_by_text("Больше шести", exact=True)

    def layout(width):
        p.set_viewport_size({"width": width, "height": 820})
        a, b = panes.evaluate_all(
            "els=>els.map(e=>{const r=e.getBoundingClientRect();return [r.x,r.y,r.width,e.scrollWidth,e.clientWidth]})"
        )
        print(width, a, b)
        for x, y, w, sw, cw in (a, b):
            assert x >= 0 and x + w <= width + 1 and sw <= cw + 1
        if width < 600:
            assert a[1] < b[1] and abs(a[0] - b[0]) < 1 and abs(a[2] - b[2]) < 1
        else:
            assert abs(a[1] - b[1]) < 1 and a[2] > 1.5 * b[2]

    layout(1440)
    guide = p.locator(".task-guide")
    expect(guide).to_have_attribute("data-side", "left")
    layout(390)
    expect(guide).to_have_attribute("data-side", "inline")
    layout(1440)
    expect(guide).to_have_attribute("data-side", "left")
    p.get_by_role("button", name="Вена", exact=True).click()
    expect(guide).to_have_count(0)
    expect(panes.first.locator("a2ui-basic-text")).to_have_text("Вена")
    for _ in range(2):
        p.get_by_label("Увеличить: Вена", exact=True).click()
    expect(warning).to_be_visible()
    layout(390)
    p.get_by_label("Переместить элемент 2 раньше").click()
    for attempt in range(2):
        expect(numbers.first).to_have_value("4")
        expect(panes.last.get_by_text("8", exact=True)).to_be_visible()
        expect(p.locator(".map-points button").first).to_have_attribute(
            "aria-pressed", "true"
        )
        if attempt == 0:
            p.reload()
    layout(320)
    p.get_by_label("Переместить элемент 1 позже").click()
    expect(numbers.nth(1)).to_have_value("4")
    for _ in range(2):
        p.get_by_label("Уменьшить: Вена", exact=True).click()
    expect(warning).to_have_count(0)
    expect(panes.last.get_by_text("6", exact=True)).to_be_visible()
    layout(1280)
    p.get_by_label("Увеличить: Вена", exact=True).click()
    rows = p.locator(".ui-sortable > li")
    rows.nth(1).locator(".ui-grip").drag_to(rows.last)
    expect(numbers.last).to_have_value("3")
    expect(p.locator(".map-points button").last).to_have_text("Вена")
    expect(panes.last.get_by_text("7", exact=True)).to_be_visible()


if __name__ == "__main__":
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        p = b.new_page()
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.route("https://**", lambda route: route.abort())
        p.goto("http://127.0.0.1:" + os.getenv("PORT", "3000") + "/?demo=1")
        check(p)
        assert not errors, errors
        b.close()
