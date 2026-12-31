import sqlite3

import pytest

from cre import SQLiteSourceStore, ingest_bytes


def test_source_store_uses_wal_and_busy_timeout(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "workspace.sqlite3"))
    with sqlite3.connect(store.database_path) as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    connection = store._connect()
    try:
        assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 30000
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA synchronous").fetchone()[0] == 1
    finally:
        connection.close()


def test_source_store_backup_is_restorable_and_integrity_checked(tmp_path):
    database = tmp_path / "live" / "workspace.sqlite3"
    store = SQLiteSourceStore(str(database))
    document = ingest_bytes(
        b"Photovoltaic coatings improve panel efficiency.",
        "https://example.test/photovoltaic",
        filename="study.txt",
    )
    store.save(document)

    backup_path = store.backup_to(tmp_path / "backups" / "workspace-backup.sqlite3")
    restored = SQLiteSourceStore(backup_path)

    assert restored.get_document(document.document_id)["original_content"] == (
        b"Photovoltaic coatings improve panel efficiency."
    )
    assert restored.integrity_check() == {
        "integrity_ok": True,
        "integrity_messages": ["ok"],
        "foreign_key_violations": [],
    }


def test_source_store_rejects_backup_over_live_database(tmp_path):
    store = SQLiteSourceStore(str(tmp_path / "workspace.sqlite3"))

    with pytest.raises(ValueError, match="must differ"):
        store.backup_to(store.database_path)



def test_source_store_handles_concurrent_document_writes(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    store = SQLiteSourceStore(str(tmp_path / "concurrent.sqlite3"))
    documents = [
        ingest_bytes(
            ("Research source %d contains reproducible observations." % index).encode(),
            "https://example.test/source-%d" % index,
            filename="source-%d.txt" % index,
        )
        for index in range(8)
    ]

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(store.save, documents))

    assert all(store.get_document(document.document_id) for document in documents)
    assert store.integrity_check()["integrity_ok"] is True
