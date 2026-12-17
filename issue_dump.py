#!/usr/bin/env python3
"""Prepare a firmware dump attached to a GitHub issue.

Only GitHub issue-attachment URLs are accepted. The downloaded file is size
limited, optionally unpacked from a zip (with traversal and zip-bomb checks),
and never executed - it is only fed to cozylife2obk.py afterwards.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ALLOWED_EXTENSIONS = {".bin", ".json", ".dump", ".fw", ".img", ".zip"}
MAX_DOWNLOAD = 32 * 1024 * 1024
MAX_ZIP_TOTAL = 64 * 1024 * 1024
MAX_ZIP_MEMBERS = 32
URL_RE = re.compile(r"https://[^\s<>\\)\"'`]+")


def _clean_url(url: str) -> str:
    return url.rstrip(".,;:!?)]}'\"`")


def find_firmware_urls(body: str) -> list[str]:
    """Return GitHub issue-attachment URLs pointing to firmware-like files."""
    found: list[str] = []
    for match in URL_RE.finditer(body or ""):
        url = _clean_url(match.group(0))
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.hostname != "github.com":
            continue
        if not parsed.path.startswith("/user-attachments/"):
            continue
        if Path(parsed.path).suffix.lower() not in ALLOWED_EXTENSIONS:
            continue
        if url not in found:
            found.append(url)
    return found


class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    """Drop the Authorization header when a redirect leaves github.com."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D102
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            old_host = urllib.parse.urlparse(req.full_url).hostname
            new_host = urllib.parse.urlparse(newurl).hostname
            if old_host != new_host:
                for attr in ("headers", "unredirected_hdrs"):
                    getattr(new, attr, {}).pop("Authorization", None)
        return new


def download(url: str, dest: Path, token: str | None = None, max_size: int = MAX_DOWNLOAD) -> int:
    headers = {"User-Agent": "cozylife2obk-ci/0.1"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, headers=headers)
    opener = urllib.request.build_opener(_SafeRedirect())
    total = 0
    with opener.open(request, timeout=120) as response, open(dest, "wb") as out:
        while True:
            chunk = response.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_size:
                raise RuntimeError(f"download exceeds {max_size} bytes")
            out.write(chunk)
    if total == 0:
        raise RuntimeError("downloaded file is empty")
    head = dest.read_bytes()[:512].lstrip().lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        raise RuntimeError("downloaded content is HTML (login page?), not a firmware dump")
    return total


def safe_extract_zip(zip_path: Path, out_dir: Path) -> Path:
    """Extract the largest allowed file from a zip, rejecting unsafe entries."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        if len(infos) > MAX_ZIP_MEMBERS:
            raise RuntimeError(f"zip has too many members ({len(infos)})")
        total = sum(info.file_size for info in infos)
        if total > MAX_ZIP_TOTAL:
            raise RuntimeError(f"zip uncompressed size exceeds {MAX_ZIP_TOTAL} bytes")

        candidates: list[tuple[int, Path]] = []
        for info in infos:
            rel = Path(info.filename)
            if rel.is_absolute() or ".." in rel.parts:
                raise RuntimeError(f"unsafe zip member: {info.filename}")
            suffix = rel.suffix.lower()
            if suffix not in ALLOWED_EXTENSIONS or suffix == ".zip":
                continue
            target = out_dir / rel.name
            written = 0
            with archive.open(info) as src, open(target, "wb") as dst:
                while True:
                    chunk = src.read(64 * 1024)
                    if not chunk:
                        break
                    written += len(chunk)
                    if written > info.file_size:
                        raise RuntimeError(f"zip member larger than declared: {info.filename}")
                    dst.write(chunk)
            candidates.append((info.file_size, target))

    if not candidates:
        raise RuntimeError("zip contains no supported firmware file")
    return max(candidates, key=lambda item: item[0])[1]


def prepare_dump(body_file: Path, out_path: Path, token: str | None = None) -> Path:
    body = body_file.read_text(encoding="utf-8", errors="replace")
    urls = find_firmware_urls(body)
    if not urls:
        raise RuntimeError(
            "no firmware attachment URL found (expected a GitHub issue attachment "
            "ending in .bin, .json, .dump, .fw, .img or .zip)"
        )

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="cozylife-dump-"))
    try:
        raw = work / "download"
        download(urls[0], raw, token=token)
        if zipfile.is_zipfile(raw):
            chosen = safe_extract_zip(raw, work / "unzip")
        else:
            chosen = raw
        shutil.copyfile(chosen, out_path)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--body-file", required=True, help="file containing the issue body")
    parser.add_argument("--out", required=True, help="where to save the prepared dump")
    parser.add_argument("--token", default=None, help="GitHub token (default: GITHUB_TOKEN)")
    args = parser.parse_args(argv)

    token = args.token or os.environ.get("GITHUB_TOKEN")
    try:
        prepared = prepare_dump(Path(args.body_file), Path(args.out), token=token)
    except Exception as exc:  # noqa: BLE001 - CLI should report any failure cleanly
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(f"OK: {prepared} ({prepared.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
