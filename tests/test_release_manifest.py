import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.release_manifest import (
    REQUIRED_STAGED, checked_version, file_record, source_version,
    verify_staging, write_artifact_manifest, write_stage_manifest,
)


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "ZONES-v1.2.3"
        self.root.mkdir()
        for relative in REQUIRED_STAGED:
            target = self.root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"nonempty candidate fixture")
        self.commit = "a" * 40

    def test_version_must_match_and_cannot_traverse(self):
        self.assertEqual(checked_version("1.2.3", "1.2.3"), "1.2.3")
        self.assertRegex(source_version(), r"^\d+\.\d+\.\d+$")
        for version in ("../../etc", "1.2.4", "v1.2.3", "1.2.3-rc1", "01.2.3"):
            with self.subTest(version=version), self.assertRaises(ValueError):
                checked_version(version, "1.2.3")

    def test_stage_requires_current_source_and_rejects_unverified_binaries(self):
        records = verify_staging(self.root)
        self.assertIn("MQL4/Include/websocket.mqh", records)
        missing = self.root / "MQL4/Include/websocket.mqh"
        missing.unlink()
        with self.assertRaises(ValueError):
            verify_staging(self.root)
        missing.write_bytes(b"source")
        (self.root / "MQL4/Experts/ZONES.ex4").write_bytes(b"old binary")
        with self.assertRaises(ValueError):
            verify_staging(self.root)

    def test_reject_empty_lfs_pointer_and_runtime_config(self):
        target = self.root / "app/ZONES/ZONES.exe"
        for bad in (b"", b"version https://git-lfs.github.com/spec/v1\n"):
            target.write_bytes(bad)
            with self.assertRaises(ValueError):
                file_record(target)
        target.write_bytes(b"exe")
        (self.root / "runtime_settings.json").write_text("{}")
        with self.assertRaises(ValueError):
            verify_staging(self.root)

    def test_hashes_exact_bytes_and_records_candidate_not_approved(self):
        write_stage_manifest(self.root, "1.2.3", self.commit)
        manifest = json.loads((self.root / "release-manifest.json").read_text())
        self.assertEqual(manifest["source_commit"], self.commit)
        self.assertEqual(manifest["status"], "candidate_only")
        self.assertNotIn("release-manifest.json", manifest["files"])
        archive = self.root.with_suffix(".zip")
        archive = archive.with_name("ZONES-v1.2.3.zip")
        archive.write_bytes(b"fixture archive")
        output = write_artifact_manifest(self.root, archive, "1.2.3", self.commit, False)
        artifacts = json.loads(output.read_text())["artifacts"]
        self.assertEqual(artifacts[archive.name], {
            "sha256": hashlib.sha256(b"fixture archive").hexdigest(),
            "size_bytes": len(b"fixture archive"),
        })
        with self.assertRaises(ValueError):
            write_artifact_manifest(self.root, archive, "1.2.3", self.commit, True)
        installer = self.root / "installer/ZONES-Setup-1.2.3.exe"
        installer.parent.mkdir()
        installer.write_bytes(b"installer fixture")
        with self.assertRaises(ValueError):
            write_artifact_manifest(self.root, archive, "1.2.3", self.commit, False)
        output = write_artifact_manifest(self.root, archive, "1.2.3", self.commit, True)
        self.assertIn(installer.name, json.loads(output.read_text())["artifacts"])


if __name__ == "__main__":
    unittest.main()
