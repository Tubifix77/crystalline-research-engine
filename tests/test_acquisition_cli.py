import json

from cre import research_cli


def test_discover_cli_persists_and_reports_candidates(tmp_path, monkeypatch, capsys):
    candidate = {
        "provider": "openalex",
        "provider_id": "https://openalex.org/W42",
        "title": "Active structures",
        "doi": "https://doi.org/10.1234/42",
        "publication_year": 2026,
        "authors": [],
        "venue": None,
        "abstract": "",
        "landing_url": "https://example.org/paper",
        "fulltext_url": None,
        "metadata": {},
    }
    monkeypatch.setattr(research_cli, "discover_openalex", lambda *args, **kwargs: [candidate])
    code = research_cli.main([
        "--db", str(tmp_path / "research.sqlite3"),
        "discover", "active structures", "--limit", "3",
    ])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output["candidate_count"] == 1
    assert output["candidates"][0]["title"] == "Active structures"
    assert output["candidates"][0]["candidate_id"]


def test_acquisition_import_requires_exact_interactive_confirmation(tmp_path, monkeypatch, capsys):
    from cre.acquisition import ResearchAcquisition

    db_path = tmp_path / "research.sqlite3"
    candidate = {
        "provider": "openalex",
        "provider_id": "https://openalex.org/W43",
        "title": "A paper",
        "doi": None,
        "publication_year": 2025,
        "authors": [],
        "venue": None,
        "abstract": "",
        "landing_url": "https://example.org/paper",
        "fulltext_url": None,
        "metadata": {},
    }
    candidate_id = ResearchAcquisition(db_path).save_candidates([candidate])[0]
    monkeypatch.setattr("builtins.input", lambda prompt: "no")
    code = research_cli.main([
        "--db", str(db_path), "acquisition-import", candidate_id, str(tmp_path / "paper.pdf"),
    ])
    output = json.loads(capsys.readouterr().out)
    assert code == 0
    assert output["status"] == "cancelled"
    assert ResearchAcquisition(db_path).get(candidate_id)["status"] == "discovered"
