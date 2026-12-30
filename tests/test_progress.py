from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from apps.progress import service
from manage import app

client = TestClient(app)
ALL = lambda uid, day: list(service.GOALS)  # noqa: E731


def test_streak():
    assert service.streak([], "2026-12-04") == {"current": 0, "today_done": False}
    days = ["2026-11-25", "2026-11-26", "2026-12-02", "2026-12-03"]
    # Today not studied yet: the run through yesterday still counts
    assert service.streak(days, "2026-12-04") == {"current": 2, "today_done": False}
    assert service.streak(days + ["2026-12-04"], "2026-12-04") == {"current": 3, "today_done": True}
    # A missed day breaks it
    assert service.streak(days, "2026-12-05")["current"] == 0
    assert service.streak(["2026-12-31", "2027-01-01"], "2027-01-01")["current"] == 2


def test_goals_are_stable_for_a_day_and_distinct():
    picked = service.goals_for("user_a", "2026-12-04")
    assert picked == service.goals_for("user_a", "2026-12-04")
    assert len(set(picked)) == service.GOALS_PER_DAY and set(picked) <= set(service.GOALS)


def test_every_goal_is_counted():
    assert set(service._counts([])) == set(service.GOALS)


# --- Through the API (local MongoDB) ------------------------------------------------

@pytest.fixture
def db(test_db, as_user):
    service.ensure_indexes()  # the unique index is what counts a card once a day
    as_user("user_a")
    return test_db


def add_quiz(db, quiz_id="quiz_1", topic="Acids"):
    db["quizzes"].insert_one({
        "id": quiz_id, "user_id": "user_a", "title": topic, "topic": topic, "subject": "Chemistry", "difficulty": "medium",
        "attempts_count": 0, "best_score": None, "last_score": None, "created_at": datetime.now(timezone.utc),
        "questions": [{"id": f"q{i}", "question": f"Q{i}", "options": [{"id": "A", "text": "a"}, {"id": "B", "text": "b"}],
                       "correct_option_id": "A", "explanation": "", "citations": []} for i in range(4)],
    })


def submit(quiz_id, correct):
    r = client.post(f"/api/v1/quizzes/{quiz_id}/attempts", json={"answers": {f"q{i}": "A" if i < correct else "B" for i in range(4)}, "tz": "UTC"})
    assert r.status_code == 200 and "progress" not in r.json()


def review(card, status=200):
    r = client.post(f"/api/v1/flashcards/{card}/review", json={"result": "know", "tz": "UTC"})
    assert r.status_code == status
    return r.json()


def today():
    with patch.object(service, "goals_for", ALL):
        data = client.get("/api/v1/progress/today", params={"tz": "UTC"}).json()
    return data["streak"], {g["key"]: (g["progress"], g["done"]) for g in data["goals"]}


def test_quizzes_and_reviews_fill_the_goals(db, as_user):
    assert today() == ({"current": 0, "today_done": False}, {k: (0, False) for k in service.GOALS})
    add_quiz(db)
    submit("quiz_1", 2)
    streak, goals = today()
    assert streak == {"current": 1, "today_done": True}
    assert (goals["quiz_70"], goals["study_today"], goals["two_topics"]) == ((0, False), (1, True), (1, False))
    submit("quiz_1", 4)
    db["flashcards"].insert_one({"card_id": "card_0", "user_id": "user_a", "genre": "Biology", "topic": "Cells", "question": "q", "answer": "a"})
    review("card_0")
    assert review("card_0")["review_count"] == 2
    goals = today()[1]
    assert goals["quiz_70"] == goals["quiz_100"] == (1, True)
    assert goals["review_10"] == (1, False)  # the same card twice in a day counts once
    assert goals["two_topics"] == (2, True)

    as_user("user_b")
    review("card_0", 404)
    assert today()[0] == {"current": 0, "today_done": False}


def test_a_failed_record_never_loses_the_attempt(db):
    add_quiz(db)
    with patch.object(service, "_events", side_effect=RuntimeError("down")):
        submit("quiz_1", 4)
    assert db["quiz_attempts"].count_documents({}) == 1


def test_progress_requires_auth():
    assert client.get("/api/v1/progress/today").status_code == 401


def test_old_records_are_copied_once_and_keep_the_streak(db):
    from scripts.migrate_study_events import main
    now = datetime.now(timezone.utc)
    days = [(now.date() - timedelta(days=n)).isoformat() for n in (2, 1, 0)]
    old = lambda type_, ref, day, **meta: {"user_id": "user_a", "type": type_, "ref": ref, "xp": 0, "day": day, "meta": meta, "created_at": now}  # noqa: E731
    db["xp_events"].insert_many([
        old("manual", "quiz:1", days[0], topic="Acids"),
        old("review", f"review:card_0:{days[1]}", days[1], card_id="card_0", topic="Cells"),
        old("duel", "attempt_1", days[2], quiz_id="1", percentage=100.0, topic="Acids"),
        old("victory", "quiz:1:victory", days[2], quiz_id="1"), old("mission", "mission:x", days[2]),
    ])
    assert main() == {"copied": 3, "study_events": 3}
    assert main() == {"copied": 0, "study_events": 3}
    assert db["xp_events"].count_documents({}) == 5  # the old ones are left alone
    streak, goals = today()
    assert streak == {"current": 3, "today_done": True} and goals["quiz_100"] == (1, True)
    db["flashcards"].insert_one({"card_id": "card_0", "user_id": "user_a", "genre": "Biology", "topic": "Cells", "question": "q", "answer": "a"})
    db["study_events"].update_one({"type": "review"}, {"$set": {"day": days[2]}})
    review("card_0")
    assert db["study_events"].count_documents({"type": "review"}) == 1  # copied and new records use the same key
