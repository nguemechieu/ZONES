import os
import unittest
from pathlib import Path
from unittest.mock import patch

from src.app_paths import app_home, default_database_url
from src.db.repository.learning_repository import _normalize_sqlite_url


class AppPathsTests(unittest.TestCase):
    def test_app_home_uses_override_when_present(self) -> None:
        with patch.dict(os.environ, {"ZONES_HOME": r"C:\Temp\ZonesHome"}, clear=False):
            self.assertEqual(app_home(), Path(r"C:\Temp\ZonesHome"))

    def test_default_database_url_points_to_sqlite_file(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            database_url = default_database_url()
        self.assertTrue(database_url.startswith("sqlite:///"))
        self.assertIn("zones.db", database_url)
        self.assertTrue(_normalize_sqlite_url(database_url).is_absolute())

    def test_database_path_with_spaces_is_not_percent_encoded(self) -> None:
        path = Path.cwd() / "directory with spaces" / "zones.db"
        with patch.dict(os.environ, {"ZONES_DATABASE_PATH": str(path)}, clear=True):
            self.assertEqual(_normalize_sqlite_url(default_database_url()), path.resolve())

    def test_unsupported_remote_database_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "SQLite only"):
            _normalize_sqlite_url("postgresql://example.invalid/zones")


if __name__ == "__main__":
    unittest.main()
