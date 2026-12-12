"""Run against a production Next build with python -m scripts.check_composition."""
import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from ai_engine.a2ui_validator import A2UIValidator
from ai_engine.catalog import get_catalog
from backend.canvas import apply_messages


def validate():
    messages = json.loads(Path("frontend/lib/demo/collection.json").read_text())
    catalog = get_catalog()
    messages[0]["createSurface"]["catalogId"] = catalog.catalog_id
    result = A2UIValidator(catalog).validate({"messages": messages}, grounded_sources=[])
    assert result.valid, result.errors
    apply_messages({}, result.sanitized_spec["messages"])


def check(page, width):
    errors = []
    requests = []
    page.on("request", lambda r: requests.append(r.url) if r.resource_type in ("xhr", "fetch") else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"http://127.0.0.1:{os.getenv('PORT', '3230')}/?demo=1&example=collection")
    total = page.locator(".co-cost strong")
    scroll = page.locator(".canvas-scroll")

    def click(label):
        page.get_by_role("button", name=label, exact=True).click(timeout=4000)

    def cost(value):
        expect(total).to_have_text(value + " €")
        expect(page.locator('[data-variant=accent]')).to_contain_text(value + " €")

    cost("778")
    assert scroll.evaluate("e => e.scrollHeight > e.clientHeight && e.scrollWidth <= e.clientWidth")
    assert page.locator(".compose img").evaluate_all("imgs => imgs.length===7 && imgs.every(i=>i.naturalWidth)")
    requests.clear()
    page.get_by_role("button", name="Увеличить: Прага").press("Enter")
    cost("898")
    expect(page.locator(".co-slot")).to_have_count(7)
    page.locator(".co-pin").last.click()
    expect(page.locator(".co-gallery")).to_be_in_viewport()
    click("Искусство")
    expect(page.locator(".co-item")).to_have_count(2)
    click("Добавить: Венская опера")
    cost("913")
    expect(page.locator(".co-slot").nth(4)).to_contain_text("Венская опера")
    page.get_by_label("Прага · ставка").fill("120")
    cost("1 053")
    page.get_by_label("День 1", exact=True).fill("Пешком по центру")
    click("День 1 позже")
    expect(page.get_by_label("День 2", exact=True)).to_have_value("Пешком по центру")
    click("Уменьшить: Прага")
    cost("898")
    click("Уменьшить: Вена")
    cost("753")
    expect(page.locator(".co-slot").nth(3)).to_contain_text("Пратер")
    click("Убрать Венская опера")
    cost("738")
    assert not requests, requests
    page.reload()
    cost("738")
    expect(page.get_by_label("День 2", exact=True)).to_have_value("Пешком по центру")
    assert not errors, errors
    print(width, "OK")


if __name__ == "__main__":
    validate()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        for width in (1440, 390):
            check(browser.new_page(reduced_motion="reduce"), width)
        browser.close()
