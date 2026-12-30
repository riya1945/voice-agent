from datetime import datetime, timezone

from app.config import MONGODB_URI


class MongoStore:
    def __init__(self, uri: str = MONGODB_URI):
        if uri.startswith("mock://"):
            import mongomock
            client = mongomock.MongoClient()
        else:
            from pymongo import MongoClient
            client = MongoClient(uri, serverSelectionTimeoutMS=5000)
            client.admin.command("ping")  # fail now, not after a customer has been called
        self.db = client["repair"]

    def reset(self):
        self.db.transcripts.drop()
        self.db.decision_logs.drop()

    def save_transcript(self, call_id: str, visit: dict, turns: list, extracted: dict | None):
        self.db.transcripts.replace_one({"_id": call_id}, {
            "_id": call_id, "visit_id": visit["id"], "customer": visit["customer"],
            "turns": turns, "extracted": extracted, "created_at": datetime.now(timezone.utc)}, upsert=True)

    def save_decision(self, call_id: str, log: dict):
        self.db.decision_logs.replace_one(
            {"_id": call_id}, {"_id": call_id, **log, "created_at": datetime.now(timezone.utc)}, upsert=True)

    def human_cases(self) -> list[dict]:
        return list(self.db.decision_logs.find({"handoff.needed": True, "handoff.status": "open"})
                    .sort("handoff.priority", 1))
