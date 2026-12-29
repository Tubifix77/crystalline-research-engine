from playwright.sync_api import sync_playwright, expect
import os

BASE_URL = os.environ.get("VISUALIZER_URL", "http://127.0.0.1:8000/visualizer.html")

def main():
    page_errors = []
    console_errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 720})
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(BASE_URL, wait_until="networkidle", timeout=45000)
        page.wait_for_function(
            "window.visualizerReady === true || Boolean(document.querySelector('#loading-error')?.textContent)",
            timeout=30000
        )

        startup_error = page.locator("#loading-error").inner_text()
        assert not startup_error, f"Visualizer startup failed: {startup_error}"
        assert page.locator("#canvas-container canvas").count() == 1, "WebGL canvas was not created"
        expect(page.locator("#node-count-display")).to_contain_text("Nodes: 14")
        expect(page.locator("#node-count-display")).to_contain_text("Edges: 1")

        page.get_by_role("button", name="Controls").click()
        expect(page.locator("#controls")).to_have_class("panel visible")
        page.get_by_role("button", name="Hide edges").click()
        page.get_by_role("button", name="Show edges").wait_for()

        page.locator("#canvas-container canvas").click(position={"x": 640, "y": 360})
        page.wait_for_function("window.visualizerPulseCount > 0", timeout=3000)
        assert not page_errors, "Page errors: " + "; ".join(page_errors)
        assert not console_errors, "Console errors: " + "; ".join(console_errors)
        browser.close()

    print("Visualizer browser smoke test passed.")

if __name__ == "__main__":
    main()
