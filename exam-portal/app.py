from flask import Flask, render_template, request, redirect, url_for, session, jsonify
from flask_session import Session
import json
import os
import random
import secrets
from datetime import datetime

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-secret-key-please")

# ---------------------------------------------------------------------------
# Server-side session configuration
# (Fixes "session cookie is too large" warning — session data lives on the
#  server filesystem, only a small session ID goes into the browser cookie.)
# ---------------------------------------------------------------------------
SESSION_DIR = os.path.join(os.path.dirname(__file__), "flask_session")
os.makedirs(SESSION_DIR, exist_ok=True)

app.config["SESSION_TYPE"] = "filesystem"
app.config["SESSION_FILE_DIR"] = SESSION_DIR
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_USE_SIGNER"] = True
app.config["SESSION_KEY_PREFIX"] = "exam_"
Session(app)

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
RESULTS_FILE = os.environ.get(
    "RESULTS_FILE",
    os.path.join(DATA_DIR, "results.json")
)

# ---------------------------------------------------------------------------
# Exam configuration
# ---------------------------------------------------------------------------
EXAMS = {
    "docker": {
        "title": "Docker",
        "short": "Docker",
        "level": "Junior-Level",
        "minutes": 40,
        "question_count": 40,
        "file": "docker.json",
    },
    "linux": {
        "title": "Linux",
        "short": "Linux",
        "level": "Junior-Level",
        "minutes": 40,
        "question_count": 40,
        "file": "linux.json",
    },
    "networking": {
        "title": "Networking",
        "short": "Networking",
        "level": "Junior-Level",
        "minutes": 40,
        "question_count": 40,
        "file": "networking.json",
    },
    "frontend": {
        "title": "Frontend",
        "short": "Frontend",
        "level": "Junior-Level",
        "minutes": 40,
        "question_count": 40,
        "file": "frontend.json",
    },
}

PASS_MARK = 70  # percent


# ---------------------------------------------------------------------------
# Data helpers
# ---------------------------------------------------------------------------
def load_questions(exam_key):
    """Load the question bank for a given exam key."""
    path = os.path.join(DATA_DIR, EXAMS[exam_key]["file"])
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def load_results():
    if not os.path.exists(RESULTS_FILE):
        return []
    try:
        with open(RESULTS_FILE, encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, list) else []
    except (json.JSONDecodeError, OSError):
        return []


def save_results(results):
    os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)
    tmp = RESULTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)
    os.replace(tmp, RESULTS_FILE)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html", exams=EXAMS)


@app.route("/start", methods=["POST"])
def start():
    candidate = request.form.get("candidate", "").strip()
    exam_key = request.form.get("exam", "").strip().lower()

    if not candidate:
        return redirect(url_for("index", error="Please enter candidate name."))

    if exam_key not in EXAMS:
        return redirect(url_for("index", error="Please select a valid exam."))

    bank = load_questions(exam_key)
    needed = EXAMS[exam_key]["question_count"]

    if len(bank) < needed:
        return redirect(url_for(
            "index",
            error=f'{EXAMS[exam_key]["title"]} needs at least {needed} questions, '
                  f'but only {len(bank)} are available.'
        ))

    # Random selection for each attempt
    selected = random.sample(bank, needed)

    session.clear()
    session["candidate"] = candidate
    session["exam_key"] = exam_key
    session["exam_id"] = secrets.token_hex(4).upper()
    session["started_at"] = datetime.now().isoformat(timespec="seconds")
    session["questions"] = selected
    session["submitted"] = False

    # --- DEBUG ---
    print(f">>> [start] candidate={candidate!r} exam_key={exam_key!r} "
          f"picked={len(selected)} from bank={len(bank)}")
    print(f">>> [start] q1 cat={selected[0].get('cat')!r} "
          f"q1 text={selected[0]['q'][:60]!r}")

    return redirect(url_for("exam"))


@app.route("/exam")
def exam():
    if "candidate" not in session or "questions" not in session:
        print(">>> [exam] missing session, redirecting to index")
        return redirect(url_for("index"))

    exam_key = session["exam_key"]

    # Guard against a stale session pointing at an invalid exam key
    if exam_key not in EXAMS:
        session.clear()
        return redirect(url_for("index"))

    exam_cfg = EXAMS[exam_key]

    # Never send the correct answer to the browser
    safe = []
    for q in session["questions"]:
        safe.append({
            "q": q["q"],
            "o": q["o"],
            "cat": q.get("cat", ""),
        })

    # --- DEBUG ---
    print(f">>> [exam] rendering exam_key={exam_key!r} "
          f"title={exam_cfg['title']!r} q1cat={safe[0]['cat']!r}")

    return render_template(
        "exam.html",
        candidate=session["candidate"],
        exam_id=session["exam_id"],
        exam=exam_cfg,
        questions=safe,
        minutes=exam_cfg["minutes"],
    )


@app.route("/submit", methods=["POST"])
def submit():
    if "candidate" not in session or "questions" not in session:
        return jsonify({"error": "No active exam."}), 400

    if session.get("submitted"):
        return jsonify({"error": "Exam already submitted."}), 400

    payload = request.get_json(silent=True) or {}
    answers = payload.get("answers", {})

    questions = session["questions"]
    correct = 0
    review = []

    for i, q in enumerate(questions):
        selected = answers.get(str(i))

        selected_index = None
        selected_answer = "Not answered"

        if selected is not None:
            try:
                selected_index = int(selected)
                if 0 <= selected_index < len(q["o"]):
                    selected_answer = q["o"][selected_index]
                else:
                    selected_index = None
            except (ValueError, TypeError):
                selected_index = None

        correct_index = int(q["a"])
        correct_answer = q["o"][correct_index]

        is_correct = selected_index == correct_index
        if is_correct:
            correct += 1

        review.append({
            "number": i + 1,
            "question": q["q"],
            "category": q.get("cat", ""),
            "selected_answer": selected_answer,
            "correct_answer": correct_answer,
            "is_correct": is_correct,
        })

    total = len(questions)
    wrong = total - correct
    percentage = round((correct / total) * 100, 1) if total else 0
    passed = percentage >= PASS_MARK

    result = {
        "exam_id": session["exam_id"],
        "candidate": session["candidate"],
        "exam_key": session["exam_key"],
        "exam": EXAMS[session["exam_key"]]["title"],
        "level": EXAMS[session["exam_key"]]["level"],
        "correct": correct,
        "wrong": wrong,
        "total": total,
        "percentage": percentage,
        "result": "PASS" if passed else "FAIL",
        "started_at": session.get("started_at"),
        "submitted_at": datetime.now().isoformat(timespec="seconds"),
        "review": review,
    }

    results = load_results()
    results.insert(0, result)
    save_results(results)

    session["submitted"] = True
    session["last_result"] = {
        k: result[k] for k in (
            "exam_id", "candidate", "exam_key", "exam", "level",
            "correct", "wrong", "total", "percentage", "result",
            "started_at", "submitted_at",
        )
    }

    return jsonify({
        "redirect": url_for("result_detail", exam_id=result["exam_id"])
    })


@app.route("/result/<exam_id>")
def result_detail(exam_id):
    result = None

    for item in load_results():
        if item.get("exam_id") == exam_id:
            result = item
            break

    if not result and session.get("last_result", {}).get("exam_id") == exam_id:
        result = session["last_result"]

    if not result:
        return redirect(url_for("results"))

    return render_template(
        "result.html",
        result=result,
        review=result.get("review", []),
    )


@app.route("/results")
def results():
    return render_template("results.html", results=load_results())


@app.post("/delete-result/<exam_id>")
def delete_result(exam_id):
    results = load_results()
    results = [item for item in results if item.get("exam_id") != exam_id]
    save_results(results)
    return redirect(url_for("results"))


@app.route("/clear-results", methods=["POST"])
def clear_results():
    save_results([])
    return redirect(url_for("results"))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080, debug=True)