"""Generate local, unpublished ZONES release evidence; no network or signing."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
SHA_RE = re.compile(r"[a-f0-9]{40}")
LFS_POINTER = b"version https://git-lfs.github.com/spec/v1"
REQUIRED_STAGED = (
    "app/ZONES/ZONES.exe",
    "docs/README.md",
    "docs/LICENSE",
    "docs/INSTALL.md",
    "docs/RELEASE.md",
    "docs/GITHUB_RELEASE_CHECKLIST.md",
    "docs/wiki/Home.md",
    "MQL4/Experts/ZONES.mq4",
    "MQL4/Include/websocket.mqh",
    "MQL4/Indicators/ZigZag.mq4",
)


def checked_version(value: str, expected: str) -> str:
    if not VERSION_RE.fullmatch(value) or value != expected:
        raise ValueError("Release version must exactly match app/src/version.py (X.Y.Z)")
    return value


def source_version() -> str:
    version = runpy.run_path(str(ROOT / "app/src/version.py"))["__version__"]
    return checked_version(version, version)


def git_commit() -> str:
    sha = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    if not SHA_RE.fullmatch(sha):
        raise ValueError("Cannot establish exact source commit")
    return sha


def require_clean_checkout() -> str:
    if subprocess.check_output(
        ["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, text=True
    ).strip():
        raise ValueError("Release build requires a clean tracked checkout")
    return git_commit()


def file_record(path: Path, *, allow_empty: bool = False) -> dict[str, object]:
    if path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or unsafe release file: {path.name}")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        first = stream.read(1024 * 1024)
        if (not first and not allow_empty) or first.startswith(LFS_POINTER):
            raise ValueError(f"Empty or unresolved Git LFS file: {path.name}")
        digest.update(first)
        size += len(first)
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
            size += len(chunk)
    return {"sha256": digest.hexdigest(), "size_bytes": size}


def verify_staging(root: Path) -> dict[str, dict[str, object]]:
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Invalid release staging directory")
    for relative in REQUIRED_STAGED:
        file_record(root / relative)
    records = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Symlink in release staging: {path.name}")
        if path.is_dir():
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "release-manifest.json":
            continue
        if (
            path.name.lower() in {".env", "config.ini", "runtime_settings.json", "signal_model.json"}
            or path.suffix.lower() in {".log", ".db", ".sqlite", ".sqlite3", ".jsonl", ".pkl", ".key", ".pem"}
            or (relative.startswith("MQL4/") and path.suffix.lower() in {".dll", ".ex4", ".set"})
        ):
            # Public CA bundles in the frozen Python app may legitimately end in
            # .pem; only explicit reviewed assets belong in staging.
            if not (relative.startswith("app/ZONES/") and path.name.lower() == "cacert.pem"):
                raise ValueError(f"Forbidden runtime or unverified compiled file: {relative}")
        records[relative] = file_record(path, allow_empty=relative.startswith("app/ZONES/") and relative not in REQUIRED_STAGED)
    return records


def candidate_metadata(version: str, commit: str, tests_skipped: bool = False) -> dict[str, object]:
    if not VERSION_RE.fullmatch(version) or not SHA_RE.fullmatch(commit):
        raise ValueError("Invalid release version or source commit")
    return {
        "product": "ZONES", "version": version, "source_commit": commit,
        "platform": "windows", "status": "candidate_only",
        "tests": "skipped" if tests_skipped else "required_by_build",
        "built_at": datetime.now(timezone.utc).isoformat(),
    }


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_stage_manifest(root: Path, version: str, commit: str,
                         tests_skipped: bool = False) -> None:
    payload = candidate_metadata(version, commit, tests_skipped)
    payload["files"] = verify_staging(root)
    write_json(root / "release-manifest.json", payload)


def write_artifact_manifest(root: Path, archive: Path, version: str, commit: str,
                            expect_installer: bool, tests_skipped: bool = False) -> Path:
    payload = candidate_metadata(version, commit, tests_skipped)
    if archive.name != f"ZONES-v{version}.zip":
        raise ValueError("Archive filename does not match version")
    artifacts = {archive.name: file_record(archive)}
    installer = root / "installer" / f"ZONES-Setup-{version}.exe"
    if expect_installer:
        artifacts[installer.name] = file_record(installer)
    elif installer.exists():
        raise ValueError("Unexpected installer in zip-only candidate")
    payload["artifacts"] = artifacts
    manifest = archive.with_name(f"ZONES-v{version}-artifacts.json")
    write_json(manifest, payload)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("version")
    sub.add_parser("source")
    sub.add_parser("check-assets")
    for action in ("stage", "artifacts"):
        command = sub.add_parser(action)
        command.add_argument("--root", required=True, type=Path)
        command.add_argument("--version", required=True)
        command.add_argument("--commit", required=True)
        command.add_argument("--tests-skipped", action="store_true")
        if action == "artifacts":
            command.add_argument("--archive", required=True, type=Path)
            command.add_argument("--expect-installer", action="store_true")
    args = parser.parse_args()
    if args.action == "version":
        print(source_version())
        return
    if args.action == "source":
        print(require_clean_checkout())
        return
    if args.action == "check-assets":
        for name in ("Zones.png", "Zones.ico"):
            file_record(ROOT / "app/src/assets" / name)
        return
    checked_version(args.version, source_version())
    if args.commit != git_commit():
        raise ValueError("Source commit changed during candidate packaging")
    if args.action == "stage":
        write_stage_manifest(args.root, args.version, args.commit, args.tests_skipped)
    else:
        write_artifact_manifest(args.root, args.archive, args.version, args.commit, args.expect_installer, args.tests_skipped)


if __name__ == "__main__":
    main()
