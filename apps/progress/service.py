"""The day streak and today's goals, worked out from a record of what the student studied on each day."""
import logging
import random
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional

from pymongo import ASCENDING
from pymongo.errors import DuplicateKeyError

from apps.usage import service as usage
from core.mongo import get_database

logger = logging.getLogger(__name__)

GOALS_PER_DAY = 3
# key: (title, how many)
GOALS = {
    "quiz_70": ("Score 70% or more on a quiz", 1),
    "quiz_100": ("Score 100% on a quiz", 1),
    "review_10": ("Review 10 cards", 10),
    "two_topics": ("Study 2 different topics", 2),
    "new_set": ("Make a new quiz or flashcards", 1),
    "study_today": ("Study something today", 1),
}


def _events():
    return get_database()["study_events"]


def ensure_indexes():
    # Reviewing the same card twice in a day counts once
    _events().create_index([("user_id", ASCENDING), ("day", ASCENDING), ("type", ASCENDING), ("ref", ASCENDING)], unique=True)


def record(user_id: str, type_: Literal["quiz", "review", "made"], ref: str, topic: Optional[str], tz: Optional[str],
           percentage: Optional[float] = None) -> None:
    """Never fails: what the student just did is already saved, and must not be lost over a streak."""
    try:
        _events().insert_one({"user_id": user_id, "day": usage.local_day(tz), "type": type_, "ref": ref, "topic": topic,
                              "percentage": percentage, "created_at": datetime.now(timezone.utc)})
    except DuplicateKeyError:
        pass
    except Exception as e:
        logger.error(f"Recording {type_} {ref} failed: {e}")


def streak(days: List[str], today: str) -> dict:
    """The run of days in a row up to today. A today without studying yet doesn't break it."""
    studied, cursor, current = set(days), date.fromisoformat(today), 0
    if today not in studied:
        cursor -= timedelta(days=1)
    while cursor.isoformat() in studied:
        current += 1
        cursor -= timedelta(days=1)
    return {"current": current, "today_done": today in studied}


def goals_for(user_id: str, day: str) -> List[str]:
    # Seeded so the same goals show all day, without storing them
    return random.Random(f"{user_id}:{day}").sample(sorted(GOALS), GOALS_PER_DAY)


def _counts(events: List[dict]) -> Dict[str, int]:
    scores = [e["percentage"] for e in events if e["type"] == "quiz"]
    return {
        "quiz_70": sum(s >= 70 for s in scores),
        "quiz_100": sum(s == 100 for s in scores),
        "review_10": sum(e["type"] == "review" for e in events),
        "two_topics": len({e["topic"] for e in events if e["topic"]}),
        "new_set": sum(e["type"] == "made" for e in events),
        "study_today": len(events),
    }


def today(user_id: str, tz: Optional[str]) -> dict:
    day = usage.local_day(tz)
    counts = _counts(list(_events().find({"user_id": user_id, "day": day})))
    goals = [(key, *GOALS[key]) for key in goals_for(user_id, day)]
    return {
        "streak": streak(_events().distinct("day", {"user_id": user_id}), day),
        "goals": [{"key": key, "title": title, "goal": goal, "progress": min(goal, counts[key]), "done": counts[key] >= goal}
                  for key, title, goal in goals],
    }
