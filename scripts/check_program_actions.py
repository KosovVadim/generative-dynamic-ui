"""Offline smoke test with installed frontend dependencies and Playwright Chromium."""
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
ENTRY = """
import {createRoot} from 'react-dom/client';
import {Program} from './lib/program';
const source = `
s.total ??= 0;
if (action === 'row') s.total += Number(f.amount);
if (action === 'manual') s.total += Number(f.amount);
return '<input name="amount" value="999">' +
  '<button class="primary" data-action="noop">No effect</button>' +
  '<button data-scope data-action="row" data-amount="200">Row</button>' +
  '<article data-scope><input name="amount" value="40">' +
  '<button data-action="manual">Manual</button></article><p>Total ' + s.total + '</p>';
`;
window.saved = [];
createRoot(document.querySelector('main')).render(
  <Program source={source} state="{}" save={s => window.saved.push(JSON.parse(s).total)}/>
);
"""


def check():
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        for filename, source in (("app.js", ENTRY), ("forma-program-v1.js", 'import "./lib/program.worker.js"')):
            subprocess.run([str(FRONTEND / "node_modules/esbuild/bin/esbuild"), "--bundle",
                            "--loader=tsx", "--jsx=automatic", f"--outfile={tmp}/{filename}"],
                           input=source, text=True, cwd=FRONTEND, check=True)
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page()
        page.set_default_timeout(5000)
        page.route("https://test.invalid/", lambda route: route.fulfill(
            content_type="text/html", body='<main></main><script src="/app.js"></script>'))
        for filename in ("app.js", "forma-program-v1.js"):
            page.route("https://test.invalid/" + filename,
                       lambda route: route.fulfill(path=Path(tmp) / route.request.url.split("/")[-1]))
        page.goto("https://test.invalid/")
        page.get_by_text("Total 0").wait_for()
        assert not page.get_by_role("alert").count()
        field = page.locator("input").first
        field.fill("135")
        page.get_by_text("No effect").click()
        page.get_by_role("alert").wait_for()
        assert field.input_value() == "135" and page.evaluate("saved") == []
        page.get_by_text("Row").click()
        page.get_by_text("Total 200").wait_for()
        assert not page.get_by_role("alert").count()
        page.get_by_text("Manual").click()
        page.get_by_text("Total 240").wait_for()
        assert page.evaluate("saved") == [200, 240]
        browser.close()


if __name__ == "__main__":
    check()
