"""Cross-domain local A2UI smoke test. Run with PORT and CHROMIUM like check_composition."""
import os

from playwright.sync_api import expect, sync_playwright


def check(page, width):
    page.set_viewport_size({"width": width, "height": 850})
    page.set_default_timeout(6000)
    for name in ("festival", "english", "cars", "repair", "exam"):
        page.goto(f"http://127.0.0.1:{os.getenv('PORT','3245')}/?demo=1&example={name}", timeout=45000)
        surface = page.locator(".generated-surface")
        expect(surface.locator("h1")).to_be_visible(timeout=12000)
        scroll = page.locator(".canvas-scroll")
        assert scroll.evaluate("e=>e.scrollWidth<=e.clientWidth"), (name, width)
        if name == "festival":
            surface.locator("select").first.select_option("s2")
            expect(surface.locator(".ui-kanban-column").last).to_contain_text("Неон")
        elif name == "english":
            surface.get_by_text("Показать ответ").first.click()
            expect(surface.get_by_text("A flat white, please.")).to_be_visible()
        elif name == "cars":
            surface.locator("select").select_option("road")
            expect(surface).to_contain_text("Лишние 70 см")
        elif name == "repair":
            expect(surface.locator(".co-cost strong")).to_have_text("50 700 ₽")
            page.get_by_label("Увеличить: Паркет").click()
            expect(surface.locator(".co-cost strong")).to_have_text("55 650 ₽")
        else:
            page.get_by_label("Переместить элемент 1 позже").click()
            expect(surface.locator(".ui-sortable-content").first).to_contain_text("корни")
        print(name, width, "OK", flush=True)


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        for size in (1440, 390):
            check(browser.new_page(reduced_motion="reduce"), size)
        browser.close()
