"""Append-only, content-addressed upload archive.

Every file accepted by an upload endpoint is copied into a content-addressed
archive keyed by its SHA-256 hash. Identical content is stored once (dedup),
while every upload event is recorded in an append-only manifest for
traceability. Archiving is a best-effort side-effect: it must never break an
upload, so all failures are swallowed (logged) and ``None`` is returned.

Config paths are read at call time (``config.ARCHIVE_DIR``) so the
``configure_paths()`` runtime reassignment is respected.
"""
import json
import logging
import shutil
from pathlib import Path

import app.config as config
from app.storage import file_sha256
from app.validation import now_iso


logger = logging.getLogger("sqcclims")


def archive_file(src_path, sha256=None, original_filename=None, source=None):
    try:
        src = Path(src_path).resolve()
        if not src.exists():
            logger.warning("archive_file: source does not exist: %s", src)
            return None

        if not sha256:
            sha256 = file_sha256(src)

        name_for_ext = original_filename or src.name
        extension = Path(name_for_ext).suffix

        archive_dir = config.ARCHIVE_DIR
        dest_dir = archive_dir / sha256[:2]
        dest = dest_dir / (sha256 + extension)
        dest_dir.mkdir(parents=True, exist_ok=True)

        if not dest.exists():
            shutil.copy2(src, dest)

        try:
            stored_path = str(dest.relative_to(archive_dir))
        except ValueError:
            stored_path = str(dest)

        manifest_entry = {
            "sha256": sha256,
            "original_filename": original_filename,
            "stored_path": stored_path,
            "source": source,
            "archived_at": now_iso(),
        }
        manifest_path = archive_dir / "manifest.jsonl"
        with manifest_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(manifest_entry, ensure_ascii=False) + "\n")

        return dest
    except Exception as exc:  # noqa: BLE001 - archiving must never break an upload
        logger.warning("archive_file failed for %s: %s", src_path, exc)
        return None


def verify_archived_uploads(paths):
    """Require an independent, readable archive blob and manifest entry per live upload."""
    from app.errors import ConflictError

    if not paths:
        return
    root = config.ARCHIVE_DIR.resolve()
    uploads = config.UPLOAD_DIR.resolve()
    required = set()
    try:
        for path in paths:
            target = path.resolve()
            if uploads not in target.parents or not target.is_file():
                raise ConflictError("上传原件缺失或路径异常，无法确认可恢复性，已取消删除。")
            required.add(file_sha256(target))

        # Some uploads have no digest column. Verify bytes, not filename or mtime.
        with (root / "manifest.jsonl").open(encoding="utf-8") as manifest:
            for line in manifest:
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(entry, dict):
                    continue
                sha = entry.get("sha256")
                stored = entry.get("stored_path")
                if not isinstance(sha, str) or sha not in required or not isinstance(stored, str):
                    continue
                copy = (root / stored).resolve()
                if root not in copy.parents or uploads in copy.parents or config.OUTPUT_DIR.resolve() in copy.parents:
                    continue
                if copy.is_file() and file_sha256(copy) == sha:
                    required.remove(sha)
                    if not required:
                        return
    except (OSError, ValueError, RuntimeError) as exc:
        raise ConflictError("归档副本无法核验，已取消删除。请检查归档目录和读取权限。") from exc
    raise ConflictError("找不到内容一致的归档副本，已取消删除。请先核对原件和归档。")
