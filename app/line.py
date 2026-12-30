import json

from app.config import ROOT


class ScriptedCustomer:
    # replays the replies from data/seed.json

    def __init__(self, script: dict):
        self.script = {topic: list(replies) for topic, replies in script.items()}

    def reply(self, topic: str) -> str | None:
        replies = self.script.get(topic, [])
        return replies.pop(0) if replies else None


class ConsoleCustomer:
    # you type the replies, empty line = silence

    def reply(self, topic: str) -> str | None:
        return input("   You: ").strip() or None


def scripted_customers() -> tuple[dict, dict]:
    seed = json.loads((ROOT / "data/seed.json").read_text(encoding="utf-8"))
    return ({v["id"]: v["script"] for v in seed["visits"]}, {w["id"]: w["script"] for w in seed["waiting_list"]})


class Line:
    def __init__(self, customer, show: bool = True):
        self.customer, self.show, self.turns = customer, show, []

    def _record(self, speaker: str, text: str):
        self.turns.append({"speaker": speaker, "text": text})
        if self.show and not (speaker == "customer" and isinstance(self.customer, ConsoleCustomer)):
            print(f"   {speaker.capitalize()}: {text}")

    def say(self, text: str):
        self._record("agent", text)

    def ask(self, topic: str, text: str) -> str | None:
        self.say(text)
        reply = self.customer.reply(topic)
        self._record("customer", reply if reply is not None else "(no answer)")
        return reply
