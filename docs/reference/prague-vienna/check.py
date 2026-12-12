"""Offline browser checks for the approved HTML reference. Requires Python Playwright."""

import json
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = Path(__file__).parent
data = json.loads((BASE / "state.json").read_text())
sections = json.loads((BASE / "sections.json").read_text())


def run(page, width):
    page.set_viewport_size({"width": width, "height": 900})
    page.set_content((BASE / "reference.html").read_text())
    page.set_default_timeout(3000)
    page.evaluate("document.fonts.ready")
    for section in sections:
        expect(page.locator(section["selector"])).to_have_count(1)
    assert page.evaluate("document.documentElement.scrollWidth") == width
    assert page.evaluate("Array.from(document.images).every(i=>i.naturalWidth>0)")
    assert page.evaluate("nights") == [g["length"] for g in data["user"]["groups"]]
    items = data["fixed"]["items"]
    assert page.evaluate("locations") == [
        [x["title"], x["description"], x["duration"], x["category"], x["estimateEUR"]]
        for x in items
    ]
    for k, group in enumerate(data["user"]["groups"]):
        slots = page.evaluate("(k)=>days[k].slice(0,6)", k)
        for actual, expected in zip(slots, group["slots"], strict=True):
            assert actual["name"] == expected["title"]
            assert [items[i]["id"] for i in actual["ids"]] == expected["itemIds"]

    def check(amount, days):
        assert (
            page.locator("#quick").inner_text().replace("\xa0", "").replace(" ", "")
            == f"≈{amount}€↓"
        )
        expect(page.locator("#days .row")).to_have_count(days)
        assert page.evaluate("document.documentElement.scrollWidth") == width

    check(778, 6)
    page.locator(".step button").nth(1).click()
    check(898, 7)
    expect(page.locator(".train")).to_contain_text("День 5")
    page.locator(".marker").last.click()
    expect(page.locator("#tabs .on")).to_have_text("Вена")
    page.get_by_role("button", name="Искусство", exact=True).click()
    expect(page.locator(".card")).to_have_count(2)
    page.get_by_role("button", name="Добавить · Венская опера").click()
    check(913, 7)
    page.locator(".cost input").first.fill("120")
    page.keyboard.press("Tab")
    check(1053, 7)
    page.locator(".step button").first.click()
    check(898, 6)
    page.locator(".edit").first.fill("Новый план")
    page.keyboard.press("Tab")
    page.locator("#days .round").nth(1).click()
    expect(page.locator(".edit").nth(1)).to_have_value("Новый план")
    expect(page.locator("#days .row").nth(1)).to_contain_text("Староместская площадь")
    page.locator(".step button").nth(2).click()
    check(753, 5)
    expect(page.locator("#days .row").nth(3)).to_contain_text("Пратер")
    expect(page.locator("#days .row").nth(3)).to_contain_text("Венская опера")
    expect(page.locator(".step button").nth(2)).to_be_disabled()
    page.locator("#days").get_by_role("button", name="Убрать Венская опера").click()
    check(738, 5)
    print(width, "OK")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        errors = []
        for size in (1440, 390):
            p = browser.new_page(offline=True, reduced_motion="reduce")
            p.on("pageerror", lambda e: errors.append(str(e)))
            run(p, size)
        assert not errors, errors
        browser.close()
