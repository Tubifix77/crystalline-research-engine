from playwright.sync_api import expect, sync_playwright
import os

BASE_URL = os.environ.get("VISUALIZER_URL", "http://127.0.0.1:8000/visualizer.html")


def main():
    page_errors = []
    console_errors = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"])
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(BASE_URL, wait_until="networkidle", timeout=45000)
        page.wait_for_function(
            "window.visualizerReady === true || Boolean(document.querySelector('#error')?.textContent)",
            timeout=30000,
        )

        startup_error = page.locator("#error").inner_text()
        assert not startup_error, f"Visualizer startup failed: {startup_error}"
        assert page.locator("#stage canvas").count() == 1, "WebGL canvas was not created"
        expect(page.locator("#node-count")).to_have_text("14")
        expect(page.locator("#edge-count")).to_have_text("1")
        expect(page.locator("#topic-count")).to_have_text("7")

        # Search filters the visible node count and can be cleared.
        page.get_by_role("searchbox", name="Search concepts").fill("qc_1")
        expect(page.locator("#node-count")).to_have_text("1")
        page.get_by_role("searchbox", name="Search concepts").fill("")
        expect(page.locator("#node-count")).to_have_text("14")

        # Domain selection and reset.
        page.locator("#topic-list .topic").filter(has_text="Quantum").first.click()
        expect(page.locator("#node-count")).to_have_text("5")
        page.get_by_role("button", name="Show all domains").click()
        expect(page.locator("#node-count")).to_have_text("14")

        # Visibility controls update their accessible pressed state.
        page.get_by_role("button", name="Connections", exact=True).click()
        expect(page.get_by_role("button", name="Connections off")).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Connections off").click()
        expect(page.get_by_role("button", name="Connections")).to_have_attribute("aria-pressed", "true")

        page.get_by_role("button", name="Labels", exact=True).click()
        expect(page.get_by_role("button", name="Labels off")).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Labels off").click()

        # The explicit ripple action is deterministic and should not require a canvas hit.
        page.get_by_role("button", name="Create ripple").click()
        page.wait_for_function("window.visualizerPulseCount > 0", timeout=3000)

        assert not page_errors, "Page errors: " + "; ".join(page_errors)
        assert not console_errors, "Console errors: " + "; ".join(console_errors)
        browser.close()

    print("Visualizer browser smoke test passed.")


if __name__ == "__main__":
    main()
