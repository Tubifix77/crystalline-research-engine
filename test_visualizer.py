from playwright.sync_api import expect, sync_playwright
import json
import math
import os

BASE_URL = os.environ.get("VISUALIZER_URL", "http://127.0.0.1:8000/visualizer.html")


def project_node_to_viewport(state, node, width, height):
    positions = [node["position"] for node in state["nodes"]]
    max_abs = max(0.001, max(abs(value) for position in positions for value in position))
    scale = 18 / max_abs if max_abs < 2 else (18 / max_abs if max_abs > 32 else 1)
    center = [
        sum(position[axis] for position in positions) / len(positions)
        for axis in range(3)
    ]
    x, y, z = [
        (node["position"][axis] - center[axis]) * scale
        for axis in range(3)
    ]
    distance = 34 - z
    half_height = distance * math.tan(math.radians(48 / 2))
    aspect = width / height
    screen_x = width / 2 + x / (half_height * aspect) * width / 2
    screen_y = height / 2 - y / half_height * height / 2
    return screen_x, screen_y


def main():
    page_errors = []
    console_errors = []
    with open("lattice_state.json", encoding="utf-8") as source:
        lattice_state = json.load(source)

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        # Attach listeners before navigation so startup exceptions cannot be missed.
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )

        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_function(
            "window.visualizerReady === true || Boolean(document.querySelector('#error')?.textContent)",
            timeout=30000,
        )

        startup_error = page.locator("#error").inner_text()
        assert not startup_error, f"Visualizer startup failed: {startup_error}"
        assert page.locator("#stage canvas").count() == 1, "WebGL canvas was not created"
        expected_nodes = len(lattice_state["nodes"])
        expected_edges = len(lattice_state["edges"])
        expected_topics = len({node.get("metadata", {}).get("topic", "Unclassified") for node in lattice_state["nodes"]})
        expect(page.locator("#node-count")).to_have_text(str(expected_nodes))
        expect(page.locator("#edge-count")).to_have_text(str(expected_edges))
        expect(page.locator("#topic-count")).to_have_text(str(expected_topics))
        # The checked-in sample is generated with semantic embeddings and records its provenance.
        expect(page.locator("#provenance")).to_have_text(
            "Semantic embeddings · ollama / nomic-embed-text"
        )
        expect(page.locator("#provenance")).to_have_class("semantic")
        expect(page.locator("#loading")).to_have_class("done")
        assert page.locator("#loading").evaluate(
            "(el) => getComputedStyle(el).pointerEvents === 'none'"
        ), "Dismissed loading overlay still intercepts pointer input"

        # Search filters the visible node count and can be cleared.
        search = page.get_by_role("searchbox", name="Search concepts")
        search.fill("qc_1")
        expect(page.locator("#node-count")).to_have_text("1")
        search.fill("")
        expect(page.locator("#node-count")).to_have_text("14")

        # Domain selection and reset.
        page.locator("#topic-list .topic").filter(has_text="Quantum").first.click()
        expect(page.locator("#node-count")).to_have_text("4")
        page.get_by_role("button", name="Show all domains").click()
        expect(page.locator("#node-count")).to_have_text("14")

        # Select a real rendered node, inspect it, and clear the selection.
        motion = page.locator("#motion")
        if motion.get_attribute("title") != "Disabled by your reduced-motion preference":
            if motion.get_attribute("aria-pressed") == "true":
                motion.click()
                expect(motion).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Reset view").click()
        connected_ids = set()
        for edge_key in lattice_state["edges"]:
            endpoints = edge_key.replace("->", "→").split("→")
            if len(endpoints) == 2:
                connected_ids.update(endpoint.strip() for endpoint in endpoints)
        visible_nodes = []
        for node in lattice_state["nodes"]:
            if node["id"] not in connected_ids:
                continue
            node_x, node_y = project_node_to_viewport(
                lattice_state, node, 1440, 900
            )
            if 240 < node_x < 1200 and 120 < node_y < 800:
                distance_to_center = (node_x - 720) ** 2 + (node_y - 450) ** 2
                visible_nodes.append((distance_to_center, node, node_x, node_y))
        assert visible_nodes, "No lattice node projects into the clickable viewport"
        _, selected_node, node_x, node_y = min(visible_nodes, key=lambda item: item[0])
        page.mouse.click(node_x, node_y)
        expect(page.locator("#inspector")).to_be_visible()
        expect(page.locator("#inspect-id")).to_have_text(selected_node["id"])
        page.wait_for_function(
            "() => Array.isArray(window.visualizerRippledNodeIds) && window.visualizerRippledNodeIds.length > 1"
        )
        ripple_nodes = page.evaluate("window.visualizerRippledNodeIds")
        assert selected_node["id"] in ripple_nodes
        page.keyboard.press("Escape")
        expect(page.locator("#inspector")).to_be_hidden()

        # Visibility controls update their accessible pressed state.
        page.get_by_role("button", name="Connections", exact=True).click()
        expect(page.get_by_role("button", name="Connections off")).to_have_attribute(
            "aria-pressed", "false"
        )
        page.get_by_role("button", name="Connections off").click()
        expect(page.get_by_role("button", name="Connections")).to_have_attribute(
            "aria-pressed", "true"
        )

        page.get_by_role("button", name="Labels", exact=True).click()
        expect(page.get_by_role("button", name="Labels off")).to_have_attribute(
            "aria-pressed", "false"
        )
        page.get_by_role("button", name="Labels off").click()

        # Ripple action must create and then clean up its temporary scene object.
        page.get_by_role("button", name="Create ripple").click()
        page.wait_for_function("window.visualizerPulseCount > 0", timeout=3000)
        expect(page.locator("#inspector")).to_be_hidden()

        # Reset and motion controls remain operable.
        page.get_by_role("button", name="Reset view").click()
        if motion.get_attribute("title") != "Disabled by your reduced-motion preference":
            motion.click()
            expect(motion).to_have_attribute("aria-pressed", "true")

        # A legacy export without schema or provenance metadata must remain explicitly unknown.
        legacy_state = dict(lattice_state)
        legacy_state.pop("schema_version", None)
        legacy_state.pop("embedding_provenance", None)
        page.route(
            "**/lattice_state.json",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps(legacy_state),
            ),
        )
        page.evaluate("window.visualizerReady = false")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("window.visualizerReady === true")
        expect(page.locator("#provenance")).to_have_class("unknown")
        expect(page.locator("#provenance")).to_have_text(
            "Embedding provenance unknown · legacy or unlabelled export"
        )

        # Verify the explicit semantic and non-semantic provenance states as well.
        semantic_state = dict(lattice_state)
        semantic_state["embedding_provenance"] = {
            "backend": "ollama", "model": "nomic-embed-text", "semantic": True
        }
        page.route(
            "**/lattice_state.json",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps(semantic_state),
            ),
        )
        page.evaluate("window.visualizerReady = false")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("window.visualizerReady === true")
        expect(page.locator("#provenance")).to_have_class("semantic")
        expect(page.locator("#provenance")).to_contain_text(
            "Semantic embeddings · ollama / nomic-embed-text"
        )

        demo_state = dict(lattice_state)
        demo_state["embedding_provenance"] = {
            "backend": "random-fallback", "model": None, "semantic": False
        }
        page.unroute("**/lattice_state.json")
        page.route(
            "**/lattice_state.json",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps(demo_state),
            ),
        )
        page.evaluate("window.visualizerReady = false")
        page.reload(wait_until="domcontentloaded")
        page.wait_for_function("window.visualizerReady === true")
        expect(page.locator("#provenance")).to_have_class("nonsemantic")
        expect(page.locator("#provenance")).to_contain_text(
            "NON-SEMANTIC DEMO · random-fallback"
        )

        assert not page_errors, "Page errors: " + "; ".join(page_errors)
        assert not console_errors, "Console errors: " + "; ".join(console_errors)
        browser.close()

    print("Visualizer browser smoke test passed.")


if __name__ == "__main__":
    main()
