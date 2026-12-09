import os
import secrets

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
            database = akinator2.load_database()
            character = _character_named(database, game["guess"])
            if character is None:
                abort(409, description="The guessed character is no longer in the database.")
            akinator2.merge_characters(character, game["answers"])
            akinator2.save_database(database)
            session.pop("game", None)
            flash(f"Great! I learned a little more about {character['name']}.", "success")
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

        database = akinator2.load_database()
        answers = dict(game["answers"])
        distinguishing_question = akinator2.normalize_question(raw_question)
        if distinguishing_question:
            existing_question = next(
                (
                    question
                    for question in akinator2.get_all_questions(database)
                    if question.casefold() == distinguishing_question.casefold()
                ),
                distinguishing_question,
            )
            distinguishing_question = existing_question
            answers[distinguishing_question] = 1.0

        existing_character = _character_named(database, character_name)
        if existing_character is None:
            existing_character = {"name": character_name, "_n": 1}
            existing_character.update(answers)
            database.append(existing_character)
        else:
            akinator2.merge_characters(existing_character, answers)

        if distinguishing_question and game.get("guess"):
            guessed_character = _character_named(database, game["guess"])
            if guessed_character is None:
                abort(409, description="The guessed character is no longer in the database.")
            akinator2.merge_characters(guessed_character, {distinguishing_question: 0.0})

        akinator2.save_database(database)
        session.pop("game", None)
        flash(f"Thanks! I learned about {existing_character['name']}.", "success")
        return redirect(url_for("intro"))

    return render_template("learn.html", guess=game.get("guess"), character_name="")


@app.route("/intro")
def intro():
    database = akinator2.load_database()
    return render_template(
        "intro.html",
        character_count=len(database),
        question_count=len(akinator2.get_all_questions(database)),
    )


@app.route("/")
def entry():
    return redirect(url_for("intro"))


if __name__ == "__main__":
    app.run()
