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
        page.emulate_media(reduced_motion="no-preference")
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





def project_local_position_to_viewport(position, width, height):
    x, y, z = position
    distance = 34 - z
    half_height = distance * math.tan(math.radians(48 / 2))
    aspect = width / height
    screen_x = width / 2 + x / (half_height * aspect) * width / 2
    screen_y = height / 2 - y / half_height * height / 2
    return screen_x, screen_y


def research_evidence_mode_browser_check():
    page_errors = []
    console_errors = []
    research_state = {
        "schema_version": 1,
        "graph_type": "research_evidence",
        "export_metadata": {"corpus_fingerprint": "fixture-corpus"},
        "nodes": [
            {
                "id": "claim:support",
                "type": "claim",
                "label": "Claim: treatment reduces mortality",
                "position": [-6, 0, 0],
                "metadata": {"claim_id": "support", "origin_span_id": "span-1", "claim_type": "empirical"},
            },
            {
                "id": "evidence:support",
                "type": "evidence",
                "label": "The treatment reduced mortality by 12%.",
                "position": [0, 0, 0],
                "metadata": {"evidence_id": "support", "span_id": "span-1", "char_start": 8, "char_end": 48, "passage_text": "The treatment reduced mortality by 12%.", "quote_text": "The treatment reduced mortality by 12%."},
            },
            {
                "id": "source:study",
                "type": "source",
                "label": "A research study",
                "position": [6, 0, 0],
                "metadata": {"source_location_id": "study", "source_uri": "https://example.org/study", "content_sha256": "abc123"},
            },
            {
                "id": "claim:contradiction",
                "type": "claim",
                "label": "Claim: treatment reduces adverse events",
                "position": [0, 6, 0],
                "metadata": {"claim_id": "contradiction", "origin_span_id": "span-2", "claim_type": "empirical"},
            },
            {
                "id": "evidence:contradiction",
                "type": "evidence",
                "label": "The treatment increased adverse events.",
                "position": [0, 12, 0],
                "metadata": {"evidence_id": "contradiction", "span_id": "span-2", "char_start": 0, "char_end": 40, "passage_text": "The treatment increased adverse events.", "quote_text": "The treatment increased adverse events."},
            },
        ],
        "edges": [
            {
                "id": "relation:support",
                "source": "claim:support",
                "target": "evidence:support",
                "type": "supports",
                "polarity": "attract",
                "weight": 1.0,
                "assessment_state": "source_checked_model_assessed_support",
                "metadata": {"stance": "supports", "confidence": 0.96, "rationale": "The source passage supports the claim.", "citations": [{"source_uri": "https://example.org/study", "integrity_status": "stored_source_match", "effective_verdict": "supports"}]},
            },
            {
                "id": "citation:support",
                "source": "evidence:support",
                "target": "source:study",
                "type": "provenance",
                "polarity": "attract",
                "weight": 0.25,
                "assessment_state": "source_checked",
                "metadata": {"source_uri": "https://example.org/study", "integrity_status": "stored_source_match"},
            },
            {
                "id": "relation:contradiction",
                "source": "claim:contradiction",
                "target": "evidence:contradiction",
                "type": "contradicts",
                "polarity": "repel",
                "weight": 1.0,
                "assessment_state": "source_checked_model_assessed_contradiction",
                "metadata": {"stance": "contradicts", "confidence": 0.93, "rationale": "The source reports the opposite outcome."},
            },
        ],
    }

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.emulate_media(reduced_motion="no-preference")
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.route(
            "**/research_lattice.json",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps(research_state),
            ),
        )
        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_function("window.visualizerReady === true", timeout=30000)
        page.get_by_role("button", name="Research evidence").click()
        page.wait_for_function("window.visualizerMode === 'research'", timeout=10000)

        expect(page.locator("#provenance")).to_have_class("research")
        expect(page.locator("#provenance")).to_contain_text("Research evidence graph")
        expect(page.locator("#mode-title")).to_have_text("/ Research evidence")
        expect(page.locator("#node-count")).to_have_text("5")
        expect(page.locator("#edge-count")).to_have_text("3")
        expect(page.locator("#topic-count")).to_have_text("3")
        expect(page.locator("#edge-legend")).to_be_visible()

        snapshot_before = page.evaluate("window.visualizerGraphSnapshot()")
        edge_colors = {edge["type"]: edge["color"] for edge in snapshot_before["edges"]}
        assert edge_colors == {
            "supports": "#22c55e",
            "provenance": "#06b6d4",
            "contradicts": "#ef4444",
        }
        contradiction = next(edge for edge in snapshot_before["edges"] if edge["type"] == "contradicts")
        assert contradiction["polarity"] == "repel"
        assert contradiction["assessment_state"] == "source_checked_model_assessed_contradiction"

        initial_nodes = {
            node["id"]: node["position"]
            for node in page.evaluate("window.visualizerInitialPositions")
        }
        before_distance = math.dist(
            initial_nodes["claim:contradiction"],
            initial_nodes["evidence:contradiction"],
        )
        page.wait_for_function("window.visualizerLayoutSteps > 30", timeout=3000)
        snapshot_after = page.evaluate("window.visualizerGraphSnapshot()")
        after_nodes = {node["id"]: node["position"] for node in snapshot_after["nodes"]}
        after_distance = math.dist(after_nodes["claim:contradiction"], after_nodes["evidence:contradiction"])
        assert after_distance > before_distance + 0.05, "Contradiction edge did not repel its endpoints"

        motion = page.locator("#motion")
        if motion.get_attribute("aria-pressed") == "true":
            motion.click()
            expect(motion).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Reset view").click()
        snapshot = page.evaluate("window.visualizerGraphSnapshot()")
        nodes = {node["id"]: node["position"] for node in snapshot["nodes"]}
        edge_midpoint = [
            (nodes["claim:support"][axis] + nodes["evidence:support"][axis]) / 2
            for axis in range(3)
        ]
        edge_x, edge_y = project_local_position_to_viewport(edge_midpoint, 1440, 900)
        page.mouse.click(edge_x, edge_y)
        expect(page.locator("#inspector")).to_be_visible()
        expect(page.locator("#inspect-title")).to_have_text("supports relationship")
        expect(page.locator("#inspect-summary")).to_contain_text("source_checked_model_assessed_support")
        expect(page.locator("#inspect-summary")).to_contain_text("https://example.org/study")

        claim_x, claim_y = project_local_position_to_viewport(nodes["claim:support"], 1440, 900)
        page.mouse.click(claim_x, claim_y)
        expect(page.locator("#inspect-title")).to_have_text("Claim: treatment reduces mortality")
        expect(page.locator("#inspect-summary")).to_contain_text("origin_span_id")
        page.keyboard.press("Escape")
        expect(page.locator("#inspector")).to_be_hidden()

        page.get_by_role("button", name="Exploratory").click()
        page.wait_for_function("window.visualizerMode === 'exploratory'", timeout=10000)
        expect(page.locator("#node-count")).to_have_text("14")
        expect(page.locator("#provenance")).to_have_class("semantic")
        assert not page_errors, "Page errors: " + "; ".join(page_errors)
        assert not console_errors, "Console errors: " + "; ".join(console_errors)
        browser.close()


def research_visualizer_edge_cases_browser_check():
    page_errors = []
    console_errors = []
    state = {"graph": {"schema_version": 1, "graph_type": "research_evidence", "nodes": [], "edges": []}}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"],
        )
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.emulate_media(reduced_motion="no-preference")
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.route(
            "**/research_lattice.json",
            lambda route: route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps(state["graph"]),
            ),
        )
        page.goto(BASE_URL, wait_until="domcontentloaded", timeout=45000)
        page.wait_for_function("window.visualizerReady === true", timeout=30000)

        # Empty exports are valid and render a clear empty state.
        page.get_by_role("button", name="Research evidence").click()
        page.wait_for_function("window.visualizerMode === 'research'")
        expect(page.locator("#node-count")).to_have_text("0")
        expect(page.locator("#edge-count")).to_have_text("0")
        expect(page.locator("#empty")).to_be_visible()

        # Disconnected records remain selectable, and untrusted labels stay text.
        state["graph"] = {
            "schema_version": 1,
            "graph_type": "research_evidence",
            "nodes": [
                {"id": "claim:unsafe", "type": "claim", "label": "<img src=x onerror=window.__xss=1>", "position": [-4, 0, 0], "metadata": {"claim_id": "unsafe", "text": "<script>window.__xss=2</script>"}},
                {"id": "evidence:orphan", "type": "evidence", "label": "Unlinked evidence", "position": [0, 4, 0], "metadata": {"evidence_id": "orphan", "quote_text": "An unlinked passage."}},
                {"id": "source:unused", "type": "source", "label": "Unlinked source", "position": [4, 0, 0], "metadata": {"source_uri": "https://example.org/unlinked"}},
            ],
            "edges": [],
        }
        page.get_by_role("button", name="Exploratory").click()
        page.wait_for_function("window.visualizerMode === 'exploratory'")
        page.get_by_role("button", name="Research evidence").click()
        page.wait_for_function("window.visualizerMode === 'research'")
        expect(page.locator("#node-count")).to_have_text("3")
        expect(page.locator("#edge-count")).to_have_text("0")
        motion = page.locator("#motion")
        if motion.get_attribute("aria-pressed") == "true":
            motion.click()
        page.get_by_role("button", name="Reset view").click()
        snapshot = page.evaluate("window.visualizerGraphSnapshot()")
        unsafe_position = next(node["position"] for node in snapshot["nodes"] if node["id"] == "claim:unsafe")
        x, y = project_local_position_to_viewport(unsafe_position, 1440, 900)
        page.mouse.click(x, y)
        expect(page.locator("#inspector")).to_be_visible()
        expect(page.locator("#inspect-title")).to_have_text("<img src=x onerror=window.__xss=1>")
        assert page.locator("#inspector img").count() == 0
        assert page.evaluate("window.__xss") is None
        assert page.evaluate("window.visualizerRippledNodeIds.length") == 1

        # A larger disconnected graph stays responsive and preserves its full counts.
        large_nodes = [
            {
                "id": "node:" + str(index),
                "type": ("claim", "evidence", "source")[index % 3],
                "label": "Large graph node " + str(index),
                "position": [(index % 12) - 6, ((index // 12) % 10) - 5, (index % 7) - 3],
                "metadata": {"index": index},
            }
            for index in range(120)
        ]
        large_edges = [
            {
                "id": "edge:" + str(index),
                "source": "node:" + str(index),
                "target": "node:" + str(index + 1),
                "type": "context",
                "polarity": "neutral",
                "weight": 0.35,
                "assessment_state": "unassessed",
                "metadata": {},
            }
            for index in range(119)
        ]
        state["graph"] = {
            "schema_version": 1,
            "graph_type": "research_evidence",
            "nodes": large_nodes,
            "edges": large_edges,
        }
        page.get_by_role("button", name="Exploratory").click()
        page.wait_for_function("window.visualizerMode === 'exploratory'")
        page.get_by_role("button", name="Research evidence").click()
        page.wait_for_function("window.visualizerMode === 'research'")
        expect(page.locator("#node-count")).to_have_text("120")
        expect(page.locator("#edge-count")).to_have_text("119")
        if motion.get_attribute("title") != "Disabled by your reduced-motion preference" and motion.get_attribute("aria-pressed") == "false":
            motion.click()
        page.wait_for_function("window.visualizerLayoutSteps > 0", timeout=3000)

        # Invalid coordinates are rejected without destroying the active exploratory graph.
        state["graph"] = {
            "schema_version": 1,
            "graph_type": "research_evidence",
            "nodes": [{"id": "claim:bad", "type": "claim", "label": "Bad coordinate", "position": ["Infinity", 0, 0], "metadata": {}}],
            "edges": [],
        }
        page.get_by_role("button", name="Exploratory").click()
        page.wait_for_function("window.visualizerMode === 'exploratory'")
        page.get_by_role("button", name="Research evidence").click()
        expect(page.locator("#provenance")).to_contain_text("Research export unavailable")
        expect(page.locator("#mode-title")).to_have_text("/ Explorer")
        expect(page.locator("#node-count")).to_have_text("14")

        state["graph"] = {
            "schema_version": 999,
            "graph_type": "research_evidence",
            "nodes": [],
            "edges": [],
        }
        page.get_by_role("button", name="Research evidence").click()
        expect(page.locator("#provenance")).to_contain_text("Research export unavailable")
        expect(page.locator("#mode-title")).to_have_text("/ Explorer")
        expect(page.locator("#node-count")).to_have_text("14")
        assert not page_errors, "Page errors: " + "; ".join(page_errors)
        assert not console_errors, "Console errors: " + "; ".join(console_errors)
        browser.close()


def cli_export_visualizer_smoke_check():
    import tempfile
    from pathlib import Path

    from cre import (
        ClaimEvidenceLink,
        ClaimRecord,
        EvidenceRecord,
        ExtractionRun,
        SQLiteSourceStore,
        generate_citations_for_claim,
        ingest_bytes,
    )
    from cre.research_cli import main as cli_main

    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        database = root / "research.sqlite3"
        output = root / "research_lattice.json"
        document = ingest_bytes(
            b"The study found that the intervention improved recovery.",
            "https://example.org/cli-export-study",
            filename="cli-export-study.txt",
        )
        store = SQLiteSourceStore(str(database))
        store.save(document)
        span = document.spans[0]
        run = ExtractionRun.create("claim_evidence_extraction", "visualizer-fixture")
        store.save_extraction_run(run)
        claim = ClaimRecord.from_text(
            "The intervention improved recovery.",
            span.span_id,
            run.run_id,
            claim_type="empirical",
        )
        evidence = EvidenceRecord.from_span(
            span,
            run.run_id,
            quote_text="The study found that the intervention improved recovery.",
        )
        store.save_claim(claim)
        store.save_evidence(evidence)
        store.link_claim_evidence(ClaimEvidenceLink.create(
            claim.claim_id,
            evidence.evidence_id,
            run.run_id,
            stance="supports",
            confidence=0.88,
            rationale="The passage explicitly reports improved recovery.",
        ))
        generate_citations_for_claim(store, claim.claim_id)
        assert cli_main([
            "--db", str(database),
            "export-lattice",
            "--output", str(output),
        ]) == 0
        exported = json.loads(output.read_text(encoding="utf-8"))
        assert exported["graph_type"] == "research_evidence"
        assert len(exported["nodes"]) == 3
        assert len(exported["edges"]) == 2

        page_errors = []
        console_errors = []
        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                args=["--enable-webgl", "--use-gl=angle", "--use-angle=swiftshader"],
            )
            page = browser.new_page(viewport={"width": 1440, "height": 900})
            page.emulate_media(reduced_motion="no-preference")
            page.on("pageerror", lambda error: page_errors.append(str(error)))
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.route(
                "**/research_lattice.json",
                lambda route: route.fulfill(
                    status=200, content_type="application/json",
                    body=output.read_text(encoding="utf-8"),
                ),
            )
            page.goto(BASE_URL, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_function("window.visualizerReady === true", timeout=30000)
            page.get_by_role("button", name="Research evidence").click()
            page.wait_for_function("window.visualizerMode === 'research'")
            expect(page.locator("#node-count")).to_have_text("3")
            expect(page.locator("#edge-count")).to_have_text("2")
            snapshot = page.evaluate("window.visualizerGraphSnapshot()")
            relation = next(edge for edge in snapshot["edges"] if edge["type"] == "supports")
            provenance = next(edge for edge in snapshot["edges"] if edge["type"] == "provenance")
            assert relation["polarity"] == "neutral"
            assert relation["assessment_state"] == "unassessed"
            assert provenance["color"] == "#06b6d4"
            assert not page_errors, "Page errors: " + "; ".join(page_errors)
            assert not console_errors, "Console errors: " + "; ".join(console_errors)
            browser.close()


if __name__ == "__main__":
    main()
    research_evidence_mode_browser_check()
    research_visualizer_edge_cases_browser_check()
    cli_export_visualizer_smoke_check()
