import ssl
import types
import pytest

import cre.ingestion as ingestion
from cre.ingestion import IngestionError


def test_ingest_url_certificate_error(monkeypatch):
    # Simulate a CertificateError during URL fetch
    def fake_open(*args, **kwargs):
        raise ssl.CertificateError("certificate mismatch")

    fake_opener = types.SimpleNamespace(open=fake_open)
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: fake_opener)

    with pytest.raises(IngestionError, match="certificate mismatch"):
        ingestion.ingest_url("https://example.org/paper.txt")


def test_ingest_url_hostname_mismatch(monkeypatch):
    from urllib.error import URLError

    def fake_open(*args, **kwargs):
        raise URLError(ssl.CertificateError("hostname mismatch"))

    fake_opener = types.SimpleNamespace(open=fake_open)
    monkeypatch.setattr(ingestion, "build_opener", lambda *handlers: fake_opener)

    with pytest.raises(IngestionError, match="certificate mismatch"):
        ingestion.ingest_url("https://example.org/paper.txt")
