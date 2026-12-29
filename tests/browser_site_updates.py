"""Optional real-browser smoke test. Install Playwright and set AIP_CHROME to Chrome."""
import importlib.util
import json
import os
import sys
import tempfile
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
spec = importlib.util.spec_from_file_location("aip_browser_test_builder", ROOT / "site/build_site.py")
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class Handler(SimpleHTTPRequestHandler):
    root = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(self.root), **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "public, max-age=600")
        super().end_headers()

    def log_message(self, *_):
        pass


def project(number, name):
    return {"repository_id": number, "name": name, "url": "https://github.com/alice/test-" + str(number),
            "description": "A video recorder for testing.", "category": "Developer Tools",
            "topics": ["video"], "languages": ["Python"], "stargazers_count": 1,
            "author_user_id": 7, "author_login": "alice", "added_at": "2026-12-01T00:00:00Z"}


def run():
    with tempfile.TemporaryDirectory(prefix="aip-browser-test-") as tmp:
        versions = []
        for i in range(2):
            output = Path(tmp) / str(i)
            catalog = {"generated_at": "2026-12-0" + str(i + 1) + "T00:00:00Z",
                       "projects": [project(101, "Old Video")] + ([project(102, "New Video")] if i else [])}
            builder.main(output_root=output, source_root=ROOT, catalog_data=catalog)
            versions.append(output)
        old = json.loads((versions[0] / "site-version.json").read_text())["version"]
        new = json.loads((versions[1] / "site-version.json").read_text())["version"]
        assert old != new
        Handler.root = versions[0]
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                options = {"headless": True, "args": ["--enable-webgl", "--use-angle=swiftshader"]}
                if os.environ.get("AIP_CHROME"):
                    options["executable_path"] = os.environ["AIP_CHROME"]
                browser = playwright.chromium.launch(**options)
                context = browser.new_context()
                context.add_init_script("""(() => {
                  const interval = window.setInterval;
                  window.setInterval = (fn, delay, ...args) => interval(fn, delay === 60000 ? 800 : delay === 2000 ? 100 : delay, ...args);
                })()""")
                catalog = context.new_page()
                universe = context.new_page()
                base = "http://127.0.0.1:" + str(server.server_port) + "/"
                catalog.goto(base + "catalog.html?q=video#results")
                catalog.wait_for_selector("#projects li")
                catalog.locator("#language").fill("Python")
                catalog.locator("#topic").fill("video")
                catalog.locator("#add-tag").click()
                universe.goto(base + "universe.html")
                universe.wait_for_function("document.querySelector('#project-total').textContent.trim() === '1'", timeout=30000)
                universe.locator("#universe-search").fill("video")
                Handler.root = versions[1]
                catalog.wait_for_function("window.AIPSiteUpdate.version === '" + new + "'", timeout=45000)
                catalog.wait_for_selector("#projects li")
                assert "New Video" in catalog.locator("#projects").inner_text()
                assert catalog.locator("#language").input_value() == "Python"
                assert "video" in catalog.locator("#selected-tags").inner_text().lower()
                assert catalog.url == base + "catalog.html?q=video#results"
                # The focused map search must remain in place until the user finishes editing.
                assert universe.evaluate("window.AIPSiteUpdate.version") == old
                universe.locator("#universe-search").blur()
                universe.wait_for_function("window.AIPSiteUpdate.version === '" + new + "'", timeout=45000)
                universe.wait_for_function("document.querySelector('#project-total').textContent.trim() === '2'", timeout=30000)
                assert universe.locator("#universe-search").input_value() == "video"
                universe.wait_for_function("document.querySelector('#search-results').textContent.includes('New Video')", timeout=30000)
                catalog.reload()
                catalog.wait_for_selector("#projects li")
                assert "New Video" in catalog.locator("#projects").inner_text()
                catalog.goto(base + "projects/102/")
                catalog.wait_for_function("window.AIPSiteUpdate && window.AIPSiteUpdate.version === '" + new + "'")
                assert "New Video" in catalog.locator("body").inner_text()
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    print("Browser smoke passed: catalog, search, map, filters, address and navigation.")


if __name__ == "__main__":
    run()
