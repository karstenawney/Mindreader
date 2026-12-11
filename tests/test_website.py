import tempfile
import unittest
from pathlib import Path

from website import akinator2
from website.app import app


class WebsiteGameTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.database_path = Path(self.temp_dir.name) / "characters.json"
        self.original_database_path = akinator2.DB_FILE
        self.original_backup_path = akinator2.BACKUP_FILE
        self.original_stats_path = akinator2.STATS_FILE
        akinator2.DB_FILE = str(self.database_path)
        akinator2.BACKUP_FILE = str(Path(self.temp_dir.name) / "characters.backup.json")
        akinator2.STATS_FILE = str(Path(self.temp_dir.name) / "stats.txt")
        self.addCleanup(setattr, akinator2, "DB_FILE", self.original_database_path)
        self.addCleanup(setattr, akinator2, "BACKUP_FILE", self.original_backup_path)
        self.addCleanup(setattr, akinator2, "STATS_FILE", self.original_stats_path)
        akinator2.save_database([
            {
                "name": "Known One",
                "_n": 1,
                "Are they fictional?": 1.0,
                "Do they wear a hat?": 0.0,
            },
            {
                "name": "Known Two",
                "_n": 1,
                "Are they fictional?": 0.0,
                "Do they wear a hat?": 1.0,
            },
        ])
        app.config["TESTING"] = True
        self.client = app.test_client()

    def _answer_first_question(self):
        response = self.client.get("/game?new=1")
        self.assertEqual(response.status_code, 200)
        with self.client.session_transaction() as browser_session:
            question = browser_session["game"]["question"]
        response = self.client.post(
            "/game", data={"user_answer": "yes"}, follow_redirects=False
        )
        self.assertEqual(response.status_code, 302)
        with self.client.session_transaction() as browser_session:
            guess = browser_session["game"]["guess"]
        return question, guess

    def test_correct_guess_updates_the_saved_profile(self):
        question, guess = self._answer_first_question()

        response = self.client.post(
            "/guess", data={"user_answer": "yes"}, follow_redirects=True
        )

        self.assertEqual(response.status_code, 200)
        character = next(c for c in akinator2.load_database() if c["name"] == guess)
        self.assertEqual(character["_n"], 2)
        self.assertEqual(character[question], 1.0)
        self.assertEqual(akinator2.get_completed_games(), 1)

    def test_wrong_guess_adds_character_and_contrast_question(self):
        question, guess = self._answer_first_question()
        self.client.post("/guess", data={"user_answer": "no"})
        self.assertEqual(akinator2.get_completed_games(), 0)
        response = self.client.post(
            "/learn",
            data={
                "character_name": "New Character",
                "question": "Do they have a silver cloak",
            },
            follow_redirects=True,
        )

        self.assertEqual(response.status_code, 200)
        database = akinator2.load_database()
        new_character = next(c for c in database if c["name"] == "New Character")
        guessed_character = next(c for c in database if c["name"] == guess)
        self.assertEqual(new_character["Do they have a silver cloak?"], 1.0)
        self.assertEqual(guessed_character["Do they have a silver cloak?"], 0.0)
        self.assertIn(question, new_character)
        self.assertEqual(akinator2.get_completed_games(), 1)

    def test_intro_shows_database_counts(self):
        response = self.client.get("/", follow_redirects=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"2", response.data)
        self.assertIn(b"Start a game", response.data)
        self.assertIn(b"games completed", response.data)

    def test_backup_is_created_and_refreshed_at_24_hour_intervals(self):
        created_at = 100_000
        self.assertTrue(akinator2.backup_database_if_due(now=created_at))
        backup_path = Path(akinator2.BACKUP_FILE)
        self.assertEqual(
            backup_path.read_text(encoding="utf-8"),
            self.database_path.read_text(encoding="utf-8"),
        )
        self.assertFalse(
            akinator2.backup_database_if_due(
                now=created_at + akinator2.BACKUP_INTERVAL_SECONDS - 1
            )
        )
        self.assertTrue(
            akinator2.backup_database_if_due(
                now=created_at + akinator2.BACKUP_INTERVAL_SECONDS
            )
        )

    def test_completed_game_counter_is_persisted_and_incremented(self):
        self.assertEqual(akinator2.get_completed_games(), 0)
        self.assertEqual(akinator2.record_completed_game(), 1)
        self.assertEqual(akinator2.record_completed_game(), 2)
        self.assertEqual(
            Path(akinator2.STATS_FILE).read_text(encoding="utf-8"), "2\n"
        )


if __name__ == "__main__":
    unittest.main()
