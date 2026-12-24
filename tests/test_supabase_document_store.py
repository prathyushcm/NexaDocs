"""Automated unit tests for SupabaseDocumentStore (ownership, rollback, replace, delete, JWT).

Uses an in-memory fake Supabase Storage + PostgREST client enforcing user JWT isolation.
Does NOT replace live testing against your actual Supabase project.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.storage.supabase_document_store import SupabaseDocumentStore, _assert_owned_storage_path

UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"


class _FakeBucket:
    def __init__(self, state: dict[str, Any], name: str, token: str | None) -> None:
        self._state = state
        self._name = name
        self._token = token

    def upload(self, path: str, file: bytes, file_options: dict[str, Any] | None = None) -> dict[str, str]:
        assert self._name == "nexadocs-files"
        assert self._token is not None
        if self._state.get("fail_upload"):
            raise RuntimeError("network timeout")
        owner_prefix = path.split("/", 1)[0]
        if owner_prefix != self._state["token_to_user"][self._token]:
            raise RuntimeError("new row violates row-level security policy")
        bucket = self._state["objects"].setdefault(self._name, {})
        bucket[path] = bytes(file)
        return {"path": path}

    def download(self, path: str) -> bytes:
        owner_prefix = path.split("/", 1)[0]
        if owner_prefix != self._state["token_to_user"][self._token]:
            raise RuntimeError("403 forbidden")
        bucket = self._state["objects"].setdefault(self._name, {})
        if path not in bucket:
            raise RuntimeError("404 object not found")
        return bucket[path]

    def remove(self, paths: list[str]) -> list[str]:
        if self._state.get("fail_remove"):
            raise RuntimeError("500 storage unavailable")
        bucket = self._state["objects"].setdefault(self._name, {})
        removed = []
        for p in paths:
            owner_prefix = p.split("/", 1)[0]
            if owner_prefix != self._state["token_to_user"][self._token]:
                raise RuntimeError("403 forbidden")
            if p not in bucket:
                raise RuntimeError("404 object not found")
            bucket.pop(p)
            removed.append(p)
        return removed


class _FakeTableQuery:
    def __init__(self, state: dict[str, Any], table: str, token: str | None) -> None:
        self._state = state
        self._table = table
        self._token = token
        self._op = "select"
        self._payload: dict[str, Any] | None = None
        self._filters: list[tuple[str, Any]] = []

    def select(self, *_args: Any, **_kwargs: Any) -> "_FakeTableQuery":
        self._op = "select"
        return self

    def insert(self, payload: dict[str, Any]) -> "_FakeTableQuery":
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "_FakeTableQuery":
        self._op = "update"
        self._payload = payload
        return self

    def delete(self) -> "_FakeTableQuery":
        self._op = "delete"
        return self

    def eq(self, col: str, val: Any) -> "_FakeTableQuery":
        self._filters.append((col, val))
        return self

    def order(self, *_args: Any, **_kwargs: Any) -> "_FakeTableQuery":
        return self

    def limit(self, *_args: Any, **_kwargs: Any) -> "_FakeTableQuery":
        return self

    def _matches(self, row: dict[str, Any], active_uid: str) -> bool:
        return row.get("user_id") == active_uid and all(row.get(k) == v for k, v in self._filters)

    def execute(self) -> SimpleNamespace:
        active_uid = self._state["token_to_user"][self._token]
        rows = self._state["rows"]
        if self._op == "select":
            return SimpleNamespace(data=[dict(r) for r in rows if self._matches(r, active_uid)])
        if self._op == "insert":
            assert self._payload is not None
            if self._state.get("fail_db_insert"):
                raise RuntimeError("db insert error")
            if self._payload.get("user_id") != active_uid:
                raise RuntimeError("row-level security policy violation")
            rec = dict(self._payload)
            rows.append(rec)
            return SimpleNamespace(data=[dict(rec)])
        if self._op == "update":
            assert self._payload is not None
            if self._state.get("fail_db_update"):
                raise RuntimeError("db update error")
            out = []
            for r in rows:
                if self._matches(r, active_uid):
                    r.update(self._payload)
                    out.append(dict(r))
            return SimpleNamespace(data=out)
        if self._op == "delete":
            self._state["rows"] = [r for r in rows if not self._matches(r, active_uid)]
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[])


class _FakeClient:
    def __init__(self, state: dict[str, Any], token: str | None) -> None:
        self._state = state
        self._token = token
        self.storage = SimpleNamespace(from_=lambda b: _FakeBucket(state, b, token))

    def table(self, name: str) -> _FakeTableQuery:
        return _FakeTableQuery(self._state, name, self._token)


def _make_store() -> tuple[SupabaseDocumentStore, dict[str, Any]]:
    state: dict[str, Any] = {
        "token_to_user": {"jwt-a": UUID_A, "jwt-b": UUID_B},
        "objects": {},
        "rows": [],
    }
    store = SupabaseDocumentStore(
        bucket="nexadocs-files",
        client_factory=lambda tok: _FakeClient(state, tok),
    )
    return store, state


def test_upload_metadata_columns_duplicate_and_isolation() -> None:
    store, state = _make_store()
    res = store.upload_document(UUID_A, "report.pdf", b"%PDF-1.4\nhello%%EOF", access_token="jwt-a", status="processing")
    assert res.success and res.record is not None
    rec = res.record
    for col in ("id", "user_id", "file_name", "file_type", "storage_path", "file_size_bytes", "status", "created_at", "updated_at"):
        assert col in rec
    assert rec["user_id"] == UUID_A
    assert rec["storage_path"].startswith(f"{UUID_A}/")
    assert rec["storage_path"] in state["objects"]["nexadocs-files"]

    # Duplicate upload rejected
    dup = store.upload_document(UUID_A, "report.pdf", b"%PDF-1.4\nhello%%EOF", access_token="jwt-a")
    assert not dup.success and dup.duplicate is True

    # Two-user isolation: User B cannot list, download, replace, or delete User A's doc
    ok_b, _, docs_b = store.list_documents(UUID_B, access_token="jwt-b")
    assert ok_b and docs_b == []
    dl_ok, _, dl_bytes, _ = store.download_document(UUID_B, rec["id"], access_token="jwt-b")
    assert not dl_ok and dl_bytes is None
    del_ok, _, _ = store.delete_document(UUID_B, rec["id"], access_token="jwt-b")
    assert not del_ok
    rep_b = store.upload_document(UUID_B, "hijack.txt", b"bad text", access_token="jwt-b", replace_doc_id=rec["id"])
    assert not rep_b.success

    # User A can download their own doc
    ok_dl, _, data, fname = store.download_document(UUID_A, rec["id"], access_token="jwt-a")
    assert ok_dl and data == b"%PDF-1.4\nhello%%EOF" and fname == "report.pdf"


def test_orphan_rollback_on_metadata_failure_and_invalid_files() -> None:
    store, state = _make_store()
    # Invalid files blocked before touching Storage
    bad_pdf = store.upload_document(UUID_A, "fake.pdf", b"not a pdf", access_token="jwt-a")
    assert not bad_pdf.success and not state["objects"]
    bad_txt = store.upload_document(UUID_A, "exe.txt", b"MZ\x90\x00binary", access_token="jwt-a")
    assert not bad_txt.success and not state["objects"]

    # DB metadata insert failure rolls back Storage object (zero orphan!)
    state["fail_db_insert"] = True
    failed = store.upload_document(UUID_A, "notes.txt", b"Valid plain text content.", access_token="jwt-a")
    assert not failed.success
    assert state["objects"].get("nexadocs-files", {}) == {}
    assert state["rows"] == []


def test_safe_replacement_and_rollback() -> None:
    store, state = _make_store()
    r1 = store.upload_document(UUID_A, "v1.txt", b"version one content", access_token="jwt-a", status="ready")
    assert r1.success and r1.record is not None
    doc_id = r1.record["id"]
    old_path = r1.record["storage_path"]

    # Failed DB update during replace preserves old file and cleans up new object
    state["fail_db_update"] = True
    r_fail = store.upload_document(UUID_A, "v2.txt", b"version two content", access_token="jwt-a", replace_doc_id=doc_id)
    assert not r_fail.success
    assert list(state["objects"]["nexadocs-files"].keys()) == [old_path]

    # Successful replace updates metadata and removes old Storage object
    state["fail_db_update"] = False
    r2 = store.upload_document(UUID_A, "v2.txt", b"version two content", access_token="jwt-a", status="ready", replace_doc_id=doc_id)
    assert r2.success and r2.record is not None
    new_path = r2.record["storage_path"]
    assert new_path != old_path
    assert old_path not in state["objects"]["nexadocs-files"]
    assert new_path in state["objects"]["nexadocs-files"]
    assert len(state["rows"]) == 1 and state["rows"][0]["file_name"] == "v2.txt"


def test_safe_delete_preserves_db_on_storage_error_and_blocks_traversal() -> None:
    store, state = _make_store()
    r1 = store.upload_document(UUID_A, "keep.txt", b"important text", access_token="jwt-a")
    assert r1.success and r1.record is not None
    doc_id = r1.record["id"]
    path = r1.record["storage_path"]

    # Storage failure must abort DB row deletion
    state["fail_remove"] = True
    d_fail, _, _ = store.delete_document(UUID_A, doc_id, access_token="jwt-a")
    assert not d_fail
    assert len(state["rows"]) == 1 and path in state["objects"]["nexadocs-files"]

    # Once Storage recovers, both object and DB row are removed
    state["fail_remove"] = False
    d_ok, _, removed = store.delete_document(UUID_A, doc_id, access_token="jwt-a")
    assert d_ok and removed and removed["id"] == doc_id
    assert state["rows"] == [] and path not in state["objects"]["nexadocs-files"]

    # Path traversal guards
    with pytest.raises(PermissionError):
        _assert_owned_storage_path(UUID_A, f"{UUID_B}/file.txt")
    with pytest.raises(PermissionError):
        _assert_owned_storage_path(UUID_A, f"{UUID_A}/../{UUID_B}/file.txt")
    with pytest.raises(PermissionError):
        _assert_owned_storage_path(UUID_A, "/absolute/file.txt")
