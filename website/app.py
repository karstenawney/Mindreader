import os
import secrets
import threading
import time

from flask import Flask, abort, flash, redirect, render_template, request, session, url_for

if __package__:
    from . import akinator2
else:
    import akinator2


app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

MAX_QUESTIONS = 15
ANSWER_VALUES = {"yes": 1.0, "no": 0.0, "idk": 0.5}
BACKUP_CHECK_INTERVAL_SECONDS = 60
_backup_scheduler_lock = threading.Lock()
_backup_scheduler_started = False


def _run_backup_scheduler():
    while True:
        try:
            akinator2.backup_database_if_due()
        except OSError:
            app.logger.exception("Could not create the scheduled character database backup")
        time.sleep(BACKUP_CHECK_INTERVAL_SECONDS)


@app.before_request
def _start_backup_scheduler():
    global _backup_scheduler_started
    if app.testing or _backup_scheduler_started:
        return
    with _backup_scheduler_lock:
        if not _backup_scheduler_started:
            thread = threading.Thread(
                target=_run_backup_scheduler,
                name="mindreader-database-backup",
                daemon=True,
            )
            thread.start()
            _backup_scheduler_started = True


def _new_game():
    return {
        "answers": {},
        "asked": [],
        "question": None,
        "phase": "question",
    }


def _advance_game(game, database):
    questions = akinator2.get_all_questions(database)
    answers = game["answers"]
    weights = akinator2.compute_question_weights(database, questions)
    candidates = [
        character
        for character in database
        if akinator2.score_candidate(character, answers, weights) >= 0.3
    ] if answers else list(database)
    if not candidates:
        candidates = list(database)

    ranked = sorted(
        candidates,
        key=lambda character: akinator2.score_candidate(character, answers, weights),
        reverse=True,
    )
    top_score = (
        akinator2.score_candidate(ranked[0], answers, weights) if ranked else 0.0
    )
    runner_up_score = (
        akinator2.score_candidate(ranked[1], answers, weights)
        if len(ranked) > 1
        else 0.0
    )
    confident = bool(ranked) and top_score >= 0.8 and top_score - runner_up_score > 0.15
    remaining = [question for question in questions if question not in game["asked"]]
    question_limit = min(MAX_QUESTIONS, len(questions))

    if not ranked:
        game["phase"] = "learn"
        game["guess"] = None
        game["question"] = None
    elif len(game["asked"]) >= question_limit or confident or not remaining:
        game["phase"] = "guess"
        game["guess"] = ranked[0]["name"]
        game["confidence"] = top_score
        game["question"] = None
    else:
        game["phase"] = "question"
        game["question"] = akinator2.find_best_question(candidates, remaining)


def _get_game():
    game = session.get("game")
    if not isinstance(game, dict):
        return None
    return game


def _character_named(database, name):
    return next(
        (character for character in database if character["name"].casefold() == name.casefold()),
        None,
    )


@app.route("/game", methods=["GET", "POST"])
def home():
    if request.method == "GET":
        game = _get_game()
        if request.args.get("new") or game is None or game.get("phase") in {"guess", "learn"}:
            game = _new_game()
            _advance_game(game, akinator2.load_database())
            session["game"] = game

        if game["phase"] == "guess":
            return redirect(url_for("guess"))
        if game["phase"] == "learn":
            return redirect(url_for("learn"))
        return render_template("game.html", question=game["question"])

    game = _get_game()
    if not game or game.get("phase") != "question" or not game.get("question"):
        flash("That game has ended. Start a new round to play again.", "info")
        return redirect(url_for("intro"))

    answer = request.form.get("user_answer", "").lower()
    if answer not in ANSWER_VALUES:
        flash("Choose yes, no, or I don't know to continue.", "error")
        return render_template("game.html", question=game["question"]), 400

    game["answers"][game["question"]] = ANSWER_VALUES[answer]
    game["asked"].append(game["question"])
    _advance_game(game, akinator2.load_database())
    session["game"] = game

    if game["phase"] == "guess":
        return redirect(url_for("guess"))
    if game["phase"] == "learn":
        return redirect(url_for("learn"))
    return redirect(url_for("home"))


@app.route("/guess", methods=["GET", "POST"])
def guess():
    game = _get_game()
    if not game:
        return redirect(url_for("intro"))
    if game.get("phase") == "learn":
        return redirect(url_for("learn"))
    if game.get("phase") != "guess":
        return redirect(url_for("home"))

    if request.method == "POST":
        answer = request.form.get("user_answer", "").lower()
        if answer == "yes":
            def learn_confirmed_guess(database):
                character = _character_named(database, game["guess"])
                if character is None:
                    abort(409, description="The guessed character is no longer in the database.")
                akinator2.merge_characters(character, game["answers"])
                return character["name"]

            learned_name = akinator2.update_database(learn_confirmed_guess)
            akinator2.record_completed_game()
            session.pop("game", None)
            flash(f"Great! I learned a little more about {learned_name}.", "success")
            return redirect(url_for("intro"))
        if answer == "no":
            game["phase"] = "learn"
            session["game"] = game
            return redirect(url_for("learn"))

        flash("Please tell me whether my guess was right.", "error")
        return render_template(
            "guess.html",
            guess=game["guess"],
            confidence=game["confidence"],
        ), 400

    return render_template(
        "guess.html",
        guess=game["guess"],
        confidence=game["confidence"],
    )


@app.route("/learn", methods=["GET", "POST"])
def learn():
    game = _get_game()
    if not game or game.get("phase") != "learn":
        return redirect(url_for("intro"))

    if request.method == "POST":
        character_name = request.form.get("character_name", "").strip()
        raw_question = request.form.get("question", "").strip()
        if not character_name or len(character_name) > 120:
            flash("Enter a character name of 1 to 120 characters.", "error")
            return render_template(
                "learn.html",
                guess=game.get("guess"),
                character_name=character_name,
            ), 400
        if len(raw_question) > 240:
            flash("Keep the differentiating question to 240 characters or fewer.", "error")
            return render_template(
                "learn.html",
                guess=game.get("guess"),
                character_name=character_name,
            ), 400
        if game.get("guess") and character_name.casefold() == game["guess"].casefold():
            flash("Enter the character you were thinking of, not the guess I just made.", "error")
            return render_template(
                "learn.html",
                guess=game["guess"],
                character_name=character_name,
            ), 400

        answers = dict(game["answers"])
        distinguishing_question = akinator2.normalize_question(raw_question)

        def learn_character(database):
            learned_question = distinguishing_question
            if learned_question:
                learned_question = next(
                    (
                        question
                        for question in akinator2.get_all_questions(database)
                        if question.casefold() == learned_question.casefold()
                    ),
                    learned_question,
                )
                answers[learned_question] = 1.0

            existing_character = _character_named(database, character_name)
            if existing_character is None:
                existing_character = {"name": character_name, "_n": 1}
                existing_character.update(answers)
                database.append(existing_character)
            else:
                akinator2.merge_characters(existing_character, answers)

            if learned_question and game.get("guess"):
                guessed_character = _character_named(database, game["guess"])
                if guessed_character is None:
                    abort(409, description="The guessed character is no longer in the database.")
                akinator2.merge_characters(guessed_character, {learned_question: 0.0})
            return existing_character["name"]

        learned_name = akinator2.update_database(learn_character)
        akinator2.record_completed_game()
        session.pop("game", None)
        flash(f"Thanks! I learned about {learned_name}.", "success")
        return redirect(url_for("intro"))

    return render_template("learn.html", guess=game.get("guess"), character_name="")


@app.route("/intro")
def intro():
    database = akinator2.load_database()
    return render_template(
        "intro.html",
        character_count=len(database),
        question_count=len(akinator2.get_all_questions(database)),
        games_completed=akinator2.get_completed_games(),
    )


@app.route("/")
def entry():
    return redirect(url_for("intro"))


if __name__ == "__main__":
    app.run()
