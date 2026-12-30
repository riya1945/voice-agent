from langgraph.runtime import Runtime

from app.guards import is_do_not_call, is_urgent
from app.line import Line
from app.messages import message
from app.state import CallState, Services
from app.store_pg import PgStore

MAX_DIALS = 2        # one retry when nobody answers
MAX_WRONG_KEYS = 3


def dial(line: Line, pg: PgStore, call_id: str, customer_id: int, visit_id: int | None,
         prompt: str, retry_prompt: str, valid_keys: dict[str, str]) -> str:
    # plays a key menu and returns what the customer chose
    misses = wrong = 0
    text = prompt
    while True:
        attempt = misses + wrong + 1
        raw = line.ask("keys", text)

        def save(event):
            pg.save_response(call_id, customer_id, visit_id, attempt, event, raw)

        if raw is None:
            save("no_answer")
            misses += 1
            if misses >= MAX_DIALS:
                return "no_answer"
            continue
        if raw in valid_keys:
            save("key")
            return valid_keys[raw]
        if is_urgent(raw) or is_do_not_call(raw):
            save("speech")
            return "urgent" if is_urgent(raw) else "do_not_call"
        save("wrong_key")
        wrong += 1
        if wrong >= MAX_WRONG_KEYS:
            return "wrong_key"
        text = retry_prompt


def calling_agent(state: CallState, runtime: Runtime[Services]) -> dict:
    visit, line = state["visit"], runtime.context.line
    lang = visit["language"]
    outcome = dial(
        line, runtime.context.pg, state["call_id"], visit["customer_id"], visit["id"],
        prompt=message("menu", lang, slot=visit["slot_id"], customer=visit["customer"], appliance=visit["appliance"]),
        retry_prompt=message("wrong_key", lang),
        valid_keys={"1": "confirm", "2": "cancel", "3": "reschedule"},
    )
    if outcome != "no_answer":
        line.say(message("too_many_wrong" if outcome == "wrong_key" else outcome, lang))
    return {"outcome": outcome, "turns": list(line.turns)}


def route_after_call(state: CallState) -> str:
    return "detail_agent" if state["outcome"] in ("confirm", "reschedule") else "decision_agent"
