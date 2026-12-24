"""Persistent Supabase Storage (`nexadocs-files`) & `public.documents` metadata store.

Security & consistency invariants:
- Uses ONLY the authenticated user's JWT on a fresh uncached publishable-key client
  (never a service-role key, never a globally shared client).
- Every Storage object lives at `<user_id>/<unique_filename>` and every path is
  validated against `user_id` before download or deletion.
- Rollback prevents orphaned Storage objects when metadata inserts/updates fail.
- Deletion removes Storage FIRST and aborts DB row deletion on unexpected Storage
  failure so files are never silently orphaned.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from config.settings import settings
from src.auth.auth_service import is_valid_user_id
from src.utils.file_utils import compute_sha256, format_file_size, sanitize_filename, validate_uploaded_file
from src.utils.logger import get_logger
from supabase_client import create_supabase_client, get_supabase_storage_bucket

logger = get_logger("nexadocs.supabase_docs")

_MIME_TYPES: dict[str, str] = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
}


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _is_not_found_error(exc: Exception) -> bool:
    low = str(exc or "").lower()
    return any(tok in low for tok in ("not found", "no such object", "object not found", "404"))


def _classify_storage_error(exc: Exception, action: str) -> str:
    low = str(exc or "").lower()
    if any(t in low for t in ("row-level security", "permission", "unauthorized", "forbidden", "403", "401")):
        return f"Permission denied while trying to {action}. Please verify your session and Supabase RLS policies."
    if any(t in low for t in ("duplicate", "already exists", "409")):
        return f"A conflicting file or record already exists while trying to {action}."
    if any(t in low for t in ("payload too large", "exceeded", "413")):
        return "File exceeds the configured storage size limit."
    if any(t in low for t in ("connect", "timeout", "timed out", "network", "unreachable", "ssl")):
        return f"Network error reaching Supabase while trying to {action}. Please retry."
    if any(t in low for t in ("does not exist", "could not find the table", "pgrst205", "bucket not found")):
        return f"Supabase bucket or `public.documents` table is missing or misaligned while trying to {action}."
    return f"Could not {action} in Supabase storage. Please retry."


def _assert_owned_storage_path(user_id: str, storage_path: str) -> None:
    if not is_valid_user_id(user_id):
        raise PermissionError("Invalid user identifier.")
    cleaned = str(storage_path or "")
    if (
        not cleaned
        or "\\" in cleaned
        or cleaned.startswith("/")
        or ".." in cleaned.split("/")
        or not cleaned.startswith(f"{user_id}/")
    ):
        raise PermissionError("Unauthorized storage path access blocked.")


@dataclass
class CloudUploadResult:
    success: bool
    message: str
    record: dict[str, Any] | None = None
    duplicate: bool = False


class SupabaseDocumentStore:
    """User-JWT-scoped document store backed by Supabase Storage + `public.documents`."""

    def __init__(
        self,
        *,
        bucket: str | None = None,
        client_factory: Callable[[str | None], Any] = create_supabase_client,
        token_provider: Callable[[], str | None] | None = None,
    ) -> None:
        self.bucket = (bucket or get_supabase_storage_bucket()).strip()
        self._client_factory = client_factory
        self._token_provider = token_provider

    def _client(self, user_id: str, access_token: str | None = None) -> Any:
        if not is_valid_user_id(user_id):
            raise PermissionError("Invalid authenticated user identifier.")
        tok = access_token or (self._token_provider() if self._token_provider else None)
        if not tok:
            raise PermissionError("Missing authenticated user session token.")
        return self._client_factory(tok)

    def _normalize_row(self, row: dict[str, Any]) -> dict[str, Any]:
        size_b = int(row.get("file_size_bytes") or 0)
        return {
            "id": str(row.get("id") or ""),
            "user_id": str(row.get("user_id") or ""),
            "file_name": str(row.get("file_name") or ""),
            "file_type": str(row.get("file_type") or "").lower(),
            "storage_path": str(row.get("storage_path") or ""),
            "file_size_bytes": size_b,
            "file_size_display": format_file_size(size_b),
            "status": str(row.get("status") or "uploaded"),
            "mime_type": row.get("mime_type"),
            "sha256_hash": row.get("sha256_hash"),
            "num_pages": int(row.get("num_pages") or 0),
            "num_chunks": int(row.get("num_chunks") or 0),
            "error_message": row.get("error_message"),
            "created_at": str(row.get("created_at") or ""),
            "updated_at": str(row.get("updated_at") or ""),
        }

    def list_documents(self, user_id: str, access_token: str | None = None) -> tuple[bool, str, list[dict[str, Any]]]:
        """List ONLY the authenticated user's records from `public.documents`."""
        try:
            client = self._client(user_id, access_token)
            resp = (
                client.table("documents")
                .select(
                    "id, user_id, file_name, file_type, storage_path, file_size_bytes, "
                    "status, mime_type, sha256_hash, num_pages, num_chunks, error_message, "
                    "created_at, updated_at"
                )
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return True, "", [self._normalize_row(r) for r in rows if str(r.get("user_id")) == user_id]
        except PermissionError as exc:
            return False, str(exc), []
        except Exception as exc:
            logger.warning("Supabase list_documents failed: %s", type(exc).__name__)
            return False, _classify_storage_error(exc, "list documents"), []

    def get_document(self, user_id: str, doc_id: str, access_token: str | None = None) -> dict[str, Any] | None:
        if not doc_id:
            return None
        try:
            client = self._client(user_id, access_token)
            resp = (
                client.table("documents")
                .select(
                    "id, user_id, file_name, file_type, storage_path, file_size_bytes, "
                    "status, mime_type, sha256_hash, num_pages, num_chunks, error_message, "
                    "created_at, updated_at"
                )
                .eq("id", doc_id)
                .eq("user_id", user_id)
                .limit(1)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            if not rows:
                return None
            row = rows[0]
            if str(row.get("user_id")) != user_id:
                return None
            return self._normalize_row(row)
        except Exception as exc:
            logger.warning("Supabase get_document failed: %s", type(exc).__name__)
            return None

    def _find_duplicate(
        self,
        user_id: str,
        file_name: str,
        file_size_bytes: int,
        sha256_hash: str | None = None,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        ok, _, docs = self.list_documents(user_id, access_token)
        if not ok:
            return None
        norm_hash = (sha256_hash or "").strip().lower()
        low = file_name.strip().lower()
        for doc in docs:
            if doc.get("status") == "failed":
                continue
            if norm_hash and str(doc.get("sha256_hash") or "").strip().lower() == norm_hash:
                return doc
            if doc["file_name"].strip().lower() == low and doc["file_size_bytes"] == file_size_bytes:
                return doc
        return None

    def upload_document(
        self,
        user_id: str,
        file_name: str,
        file_bytes: bytes,
        *,
        access_token: str | None = None,
        status: str = "uploaded",
        replace_doc_id: str | None = None,
    ) -> CloudUploadResult:
        """Validate, upload to `nexadocs-files` under `<user_id>/<unique_name>`, and save metadata.

        Rolls back the uploaded Storage object if the metadata write fails so no
        orphaned cloud files remain. Safe replacement uploads new → updates DB → removes old.
        """
        valid, reason = validate_uploaded_file(
            filename=file_name,
            file_bytes=file_bytes,
            allowed_extensions=settings.allowed_extensions,
            max_size_mb=settings.max_file_size_mb,
        )
        if not valid:
            return CloudUploadResult(success=False, message=reason)

        try:
            client = self._client(user_id, access_token)
        except PermissionError as exc:
            return CloudUploadResult(success=False, message=str(exc))

        file_hash = compute_sha256(file_bytes)
        old_record: dict[str, Any] | None = None
        if replace_doc_id:
            old_record = self.get_document(user_id, replace_doc_id, access_token)
            if old_record is None:
                return CloudUploadResult(success=False, message="Document to replace was not found or access was denied.")
        else:
            dup = self._find_duplicate(user_id, file_name, len(file_bytes), sha256_hash=file_hash, access_token=access_token)
            if dup is not None:
                return CloudUploadResult(
                    success=False,
                    duplicate=True,
                    record=dup,
                    message=f"'{file_name}' ({dup['file_size_display']}) already exists in your cloud storage. Use Replace to update it.",
                )

        safe_name = sanitize_filename(file_name)
        ext = Path(file_name).suffix.lower()
        content_type = _MIME_TYPES.get(ext, "application/octet-stream")
        doc_uuid = replace_doc_id or str(uuid.uuid4())
        unique_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
        storage_path = f"{user_id}/{unique_name}"
        _assert_owned_storage_path(user_id, storage_path)

        # 1. Upload file to private Storage bucket under user UUID folder
        try:
            client.storage.from_(self.bucket).upload(
                path=storage_path,
                file=file_bytes,
                file_options={"content-type": content_type, "upsert": "false"},
            )
        except Exception as exc:
            logger.warning("Supabase Storage upload failed: %s", type(exc).__name__)
            return CloudUploadResult(success=False, message=_classify_storage_error(exc, "upload file"))

        now_iso = _utc_now_iso()
        metadata_payload = {
            "user_id": user_id,
            "file_name": Path(file_name).name,
            "file_type": ext.lstrip("."),
            "storage_path": storage_path,
            "file_size_bytes": int(len(file_bytes)),
            "status": status,
            "mime_type": content_type,
            "sha256_hash": file_hash,
            "updated_at": now_iso,
        }

        # 2. Insert or update `public.documents` metadata (rollback Storage object on failure!)
        try:
            if replace_doc_id and old_record is not None:
                resp = (
                    client.table("documents")
                    .update(metadata_payload)
                    .eq("id", replace_doc_id)
                    .eq("user_id", user_id)
                    .execute()
                )
            else:
                metadata_payload["id"] = doc_uuid
                metadata_payload["created_at"] = now_iso
                resp = client.table("documents").insert(metadata_payload).execute()

            rows = _extract_attr(resp, "data") or []
            saved = self._normalize_row(rows[0] if rows else metadata_payload)
        except Exception as exc:
            logger.warning("Metadata save failed; rolling back Storage object: %s", type(exc).__name__)
            try:
                client.storage.from_(self.bucket).remove([storage_path])
            except Exception as rb_exc:
                logger.error("Storage rollback failed for %s: %s", storage_path, type(rb_exc).__name__)
            return CloudUploadResult(success=False, message=_classify_storage_error(exc, "save document metadata"))

        # 3. For safe replacement, remove the PREVIOUS Storage object only after DB update succeeded
        if old_record is not None and old_record["storage_path"] and old_record["storage_path"] != storage_path:
            try:
                _assert_owned_storage_path(user_id, old_record["storage_path"])
                client.storage.from_(self.bucket).remove([old_record["storage_path"]])
            except Exception as exc:
                logger.warning("Old Storage object cleanup warning during replace: %s", type(exc).__name__)
                return CloudUploadResult(
                    success=True,
                    record=saved,
                    message="Document replaced, though cleaning up the previous storage object requires retry.",
                )

        return CloudUploadResult(
            success=True,
            record=saved,
            message="Document replaced in cloud storage." if old_record else "Document uploaded to cloud storage.",
        )

    def update_document_status(self, user_id: str, doc_id: str, status: str, access_token: str | None = None) -> tuple[bool, str]:
        if not doc_id:
            return False, "Missing document ID."
        try:
            client = self._client(user_id, access_token)
            client.table("documents").update({"status": status, "updated_at": _utc_now_iso()}).eq("id", doc_id).eq("user_id", user_id).execute()
            return True, "Status updated."
        except Exception as exc:
            logger.warning("Supabase status update failed: %s", type(exc).__name__)
            return False, _classify_storage_error(exc, "update document status")

    def download_document(
        self,
        user_id: str,
        doc_id: str,
        access_token: str | None = None,
    ) -> tuple[bool, str, bytes | None, str | None]:
        """Download bytes only if the authenticated user owns both DB row and Storage path."""
        rec = self.get_document(user_id, doc_id, access_token)
        if rec is None:
            return False, "Document not found or access denied.", None, None
        try:
            _assert_owned_storage_path(user_id, rec["storage_path"])
            client = self._client(user_id, access_token)
            data = client.storage.from_(self.bucket).download(rec["storage_path"])
            if not isinstance(data, (bytes, bytearray)):
                return False, "Unexpected empty response when downloading file.", None, None
            return True, "Downloaded.", bytes(data), rec["file_name"]
        except PermissionError as exc:
            return False, str(exc), None, None
        except Exception as exc:
            logger.warning("Supabase download failed: %s", type(exc).__name__)
            return False, _classify_storage_error(exc, "download document"), None, None

    def delete_document(
        self,
        user_id: str,
        doc_id: str,
        access_token: str | None = None,
    ) -> tuple[bool, str, dict[str, Any] | None]:
        """Remove Storage object first (abort DB delete on error) to prevent orphaned files."""
        rec = self.get_document(user_id, doc_id, access_token)
        if rec is None:
            return False, "Document not found or access denied.", None

        try:
            _assert_owned_storage_path(user_id, rec["storage_path"])
            client = self._client(user_id, access_token)
        except PermissionError as exc:
            return False, str(exc), None

        # 1. Remove object from private Storage bucket first
        try:
            client.storage.from_(self.bucket).remove([rec["storage_path"]])
        except Exception as exc:
            if not _is_not_found_error(exc):
                logger.warning("Storage removal failed; preserving DB record: %s", type(exc).__name__)
                return False, _classify_storage_error(exc, "delete file from storage"), None

        # 2. Delete metadata row only after Storage removal succeeded (or object already absent)
        try:
            client.table("documents").delete().eq("id", doc_id).eq("user_id", user_id).execute()
        except Exception as exc:
            logger.warning("DB metadata delete failed after Storage removal: %s", type(exc).__name__)
            return False, _classify_storage_error(exc, "delete document record"), None

        return True, f"Deleted '{rec['file_name']}' from Supabase storage and metadata.", rec
