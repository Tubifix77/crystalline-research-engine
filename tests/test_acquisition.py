import io
import json
from types import SimpleNamespace

import pytest

from cre import acquisition


def _candidate(**overrides):
    value = {
        "provider": "openalex",
        "provider_id": "https://openalex.org/W123",
        "title": "Programmable structures",
        "doi": "https://doi.org/10.1234/example",
        "publication_year": 2025,
        "authors": ["A. Researcher"],
        "venue": "Journal of Examples",
        "abstract": "An abstract.",
        "landing_url": "https://example.org/paper",
        "fulltext_url": "https://example.org/paper.pdf",
        "metadata": {"openalex_id": "https://openalex.org/W123"},
    }
    value.update(overrides)
    return value


def test_openalex_abstract_and_candidate_parsing():
    item = {
        "id": "https://openalex.org/W1",
        "title": "A study",
        "doi": "https://doi.org/10.1/test",
        "publication_year": 2024,
        "authorships": [{"author": {"display_name": "A. Author"}}],
        "primary_location": {
            "landing_page_url": "https://example.org/article",
            "pdf_url": "https://example.org/article.pdf",
            "source": {"display_name": "Example Journal"},
        },
        "abstract_inverted_index": {"A": [0], "useful": [1], "abstract": [2]},
    }
    parsed = acquisition._candidate_from_openalex(item)
    assert parsed["title"] == "A study"
    assert parsed["authors"] == ["A. Author"]
    assert parsed["abstract"] == "A useful abstract"
    assert parsed["fulltext_url"].endswith(".pdf")


def test_discovery_uses_bounded_openalex_request(monkeypatch):
    payload = {"results": [{
        "id": "https://openalex.org/W1",
        "title": "A test paper",
        "doi": "https://doi.org/10.1234/test",
        "publication_year": 2025,
        "authorships": [{"author": {"display_name": "A. Author"}}],
        "primary_location": {
            "landing_page_url": "https://example.org/paper",
            "pdf_url": "https://example.org/paper.pdf",
            "source": {"display_name": "Example Journal"},
        },
        "abstract_inverted_index": {"Test": [0], "paper": [1]},
    }]}
    seen = {}

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()

        def geturl(self):
            return "https://api.openalex.org/works"

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["timeout"] = timeout
        return Response(json.dumps(payload).encode("utf-8"))

    monkeypatch.setattr(acquisition.urllib.request, "urlopen", fake_urlopen)
    results = acquisition.discover_openalex("active metamaterials", limit=3, timeout=7)
    assert len(results) == 1
    assert results[0]["title"] == "A test paper"
    assert results[0]["abstract"] == "Test paper"
    assert "active+metamaterials" in seen["url"]
    assert seen["timeout"] == 7


def test_candidate_persistence_and_doi_deduplication(tmp_path):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    first = store.save_candidates([_candidate()])[0]
    second = store.save_candidates([_candidate(
        provider_id="https://openalex.org/W999",
        title="Updated title",
    )])[0]
    assert first == second
    item = store.get(first)
    assert item["title"] == "Updated title"
    assert item["doi"] == "https://doi.org/10.1234/example"
    assert store.list()[0]["candidate_id"] == first


def test_access_check_marks_challenge_and_does_not_save_document(tmp_path, monkeypatch):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate()])[0]
    fake_document = SimpleNamespace(
        title="Checking your browser",
        extracted_text="Please complete the reCAPTCHA challenge.",
        media_type="text/html",
    )
    monkeypatch.setattr(acquisition, "ingest_url", lambda *args, **kwargs: fake_document)
    result = store.check_access(candidate_id)
    assert result["status"] == "needs_browser"
    assert store.get(candidate_id)["document_id"] is None


def test_access_check_classifies_full_text_candidate(tmp_path, monkeypatch):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate()])[0]
    fake_document = SimpleNamespace(
        title="Research article",
        extracted_text="x" * 1500,
        media_type="text/html",
    )
    monkeypatch.setattr(acquisition, "ingest_url", lambda *args, **kwargs: fake_document)
    assert store.check_access(candidate_id)["status"] == "access_ready"


def test_browser_handoff_uses_default_browser(monkeypatch, tmp_path):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate()])[0]
    seen = {}
    monkeypatch.setattr(acquisition, "_validate_remote_url", lambda url: None)
    monkeypatch.setattr(acquisition.webbrowser, "open", lambda url, new: seen.update(url=url, new=new) or True)
    result = store.open_in_browser(candidate_id)
    assert result["browser_opened"] is True
    assert seen["url"] == "https://example.org/paper.pdf"
    assert seen["new"] == 2


def test_browser_handoff_rejects_non_http_urls(tmp_path):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate(fulltext_url="javascript:alert(1)")])[0]
    with pytest.raises(ValueError, match="public HTTP"):
        store.open_in_browser(candidate_id)


def test_user_approved_local_import_preserves_provenance(tmp_path):
    db_path = tmp_path / "research.sqlite3"
    store = acquisition.ResearchAcquisition(db_path)
    candidate_id = store.save_candidates([_candidate()])[0]
    paper = tmp_path / "paper.txt"
    paper.write_text("A research paper with meaningful extracted text.\n" * 20, encoding="utf-8")

    result = store.import_local_file(candidate_id, paper)
    assert result["document_id"]
    assert result["association"] == "user_asserted_not_independently_verified"
    candidate = store.get(candidate_id)
    assert candidate["status"] == "imported"
    assert candidate["document_id"] == result["document_id"]

    from cre.source_store import SQLiteSourceStore
    source = SQLiteSourceStore(str(db_path)).get_document(result["document_id"])
    assert source is not None
    assert source["metadata"]["acquisition_method"] == "user_supplied_local_file"
    assert source["metadata"]["candidate_file_association"] == "user_asserted_not_independently_verified"


def test_invalid_or_empty_local_import_is_rejected(tmp_path):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate()])[0]
    with pytest.raises(ValueError, match="does not exist"):
        store.import_local_file(candidate_id, tmp_path / "missing.pdf")
    empty = tmp_path / "empty.txt"
    empty.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="source must contain non-empty bytes"):
        store.import_local_file(candidate_id, empty)


def test_openalex_rejects_non_http_source_urls():
    parsed = acquisition._candidate_from_openalex({
        "id": "https://openalex.org/W2",
        "title": "Unsafe link test",
        "primary_location": {
            "landing_page_url": "javascript:alert(1)",
            "pdf_url": "file:///etc/passwd",
        },
    })
    assert parsed["landing_url"] is None
    assert parsed["fulltext_url"] is None


def test_imported_candidate_cannot_be_reimported(tmp_path):
    store = acquisition.ResearchAcquisition(tmp_path / "research.sqlite3")
    candidate_id = store.save_candidates([_candidate()])[0]
    paper = tmp_path / "paper.txt"
    paper.write_text("A paper with enough text.\n" * 10, encoding="utf-8")
    store.import_local_file(candidate_id, paper)
    with pytest.raises(ValueError, match="already imported"):
        store.import_local_file(candidate_id, paper)
