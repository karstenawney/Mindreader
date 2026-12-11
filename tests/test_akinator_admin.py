import json
import tempfile
import unittest
from pathlib import Path

import akinator_admin


class AdminCleanupTests(unittest.TestCase):
    def test_sanitizer_normalizes_and_merges_question_variants(self):
        cleaned = akinator_admin.sanitize_character(
            {
                "name": "  Test Character  ",
                "_n": 2,
                "are they fictional": 1.0,
                "Are they fictional?": 0.0,
                "Do they have a hat?": 4.0,
                "Invalid?": float("nan"),
            },
            0,
        )

        self.assertEqual(cleaned["name"], "Test Character")
        self.assertEqual(cleaned["_n"], 2)
        self.assertEqual(cleaned["Are they fictional?"], 0.5)
        self.assertEqual(cleaned["Do they have a hat?"], 1.0)
        self.assertNotIn("Invalid?", cleaned)

    def test_clean_dry_run_does_not_modify_source(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "characters.json"
            original = json.dumps([{"name": "Character", "Trait": 2.0}])
            path.write_text(original, encoding="utf-8")
            original_db_file = akinator_admin.DB_FILE
            akinator_admin.DB_FILE = str(path)
            self.addCleanup(setattr, akinator_admin, "DB_FILE", original_db_file)

            akinator_admin.run_admin_clean(apply_changes=False)

            self.assertEqual(path.read_text(encoding="utf-8"), original)


if __name__ == "__main__":
    unittest.main()
