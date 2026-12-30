"""Copy study records from the old game into the plain ones behind the day streak and today's goals.

Only reads the old `xp_events`, and is safe to run more than once. Run right after deploying this release:
    python scripts/migrate_study_events.py
"""
import os
import sys

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from apps.progress import service as progress
from core.mongo import get_database

# The old names. The game's own rewards aren't study, so they stay behind
TYPES = {"duel": "quiz", "review": "review", "manual": "made"}


def main() -> dict:
    progress.ensure_indexes()
    db, copied = get_database(), 0
    for old in db["xp_events"].find({"type": {"$in": list(TYPES)}}):
        meta = old.get("meta") or {}
        key = {"user_id": old["user_id"], "day": old["day"], "type": TYPES[old["type"]], "ref": meta.get("card_id") or old["ref"]}
        result = db["study_events"].update_one(key, {"$setOnInsert": {
            "topic": meta.get("topic"), "percentage": meta.get("percentage"), "created_at": old["created_at"]}}, upsert=True)
        copied += result.upserted_id is not None
    return {"copied": copied, "study_events": db["study_events"].count_documents({})}


if __name__ == "__main__":
    print(main())
