"""Whose data Inky opens. There is no sign-in: the server only answers this computer (core/middleware.py)."""
import logging
import uuid
from datetime import datetime, timezone
from typing import List, Optional

from pymongo import ASCENDING, ReturnDocument
from pymongo.collection import Collection
from pymongo.errors import DuplicateKeyError

from core.mongo import get_database

logger = logging.getLogger(__name__)


class PickAccount(Exception):
    """The database holds several accounts, from when Inky had sign-in, and none is picked yet."""


class AuthService:
    @property
    def users(self) -> Collection:
        return get_database()["users"]

    @property
    def _settings(self) -> Collection:
        return get_database()["app_settings"]

    def ensure_indexes(self):
        self.users.create_index([("email", ASCENDING)], unique=True)
        self.users.create_index([("uid", ASCENDING)], unique=True)

    def current_user(self) -> dict:
        """The picked account, else the only one, else a new one."""
        picked = self._settings.find_one({"_id": "account"})
        user = picked and self.users.find_one({"uid": picked["uid"]})
        if user:
            return user
        users = list(self.users.find().limit(2))
        if len(users) > 1:
            raise PickAccount()
        return users[0] if users else self._create()

    def _create(self) -> dict:
        # The first page load sends several requests at once. The unique email index lets only one of them
        # create the account, since all of them would have no email
        new = {"uid": uuid.uuid4().hex, "display_name": None, "created_at": datetime.now(timezone.utc)}
        try:
            return self.users.find_one_and_update({"email": None}, {"$setOnInsert": new}, upsert=True,
                                                  return_document=ReturnDocument.AFTER)
        except DuplicateKeyError:
            return self.users.find_one({"email": None})

    def accounts(self) -> List[dict]:
        """Every account with what's in it, so the person can tell which one is theirs. Fullest first."""
        def count(collection: str, uid: str) -> int:
            return get_database()[collection].count_documents({"user_id": uid})

        found = [{"uid": u["uid"], "display_name": u.get("display_name"), "email": u.get("email"),
                  "pages": count("notebook_pages", u["uid"]), "files": count("documents", u["uid"]),
                  "chats": count("chat_sessions", u["uid"])} for u in self.users.find()]
        return sorted(found, key=lambda a: a["pages"] + a["files"] + a["chats"], reverse=True)

    def pick(self, uid: str) -> bool:
        if not self.users.find_one({"uid": uid}):
            return False
        self._settings.update_one({"_id": "account"}, {"$set": {"uid": uid}}, upsert=True)
        return True

    def unpick(self) -> None:
        self._settings.delete_one({"_id": "account"})

    def update_profile(self, uid: str, fields: dict) -> Optional[dict]:
        # Only fields the client sent are changed, so saving one setting never clears another
        if not fields:
            return self.users.find_one({"uid": uid})
        return self.users.find_one_and_update({"uid": uid}, {"$set": fields}, return_document=ReturnDocument.AFTER)


auth_service = AuthService()
