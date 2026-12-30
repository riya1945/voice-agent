import uuid

from langgraph.runtime import Runtime

from app.agents.calling import dial
from app.config import SLOTS
from app.line import Line
from app.messages import message
from app.schemas import CallDetails, Decision
from app.state import CallState, Services


def decide(outcome: str, details: CallDetails, unanswered: list[str], booked_slot: str, open_slots: list[str]) -> Decision:
    # first matching rule wins, most serious first
    d, wanted = details, details.preferred_slot

    if outcome == "urgent" or d.urgent:
        return Decision(status="on_hold", slot_action="keep", priority="1-urgent",
                        reason="Possible danger reported, so a human must call now; slot kept.",
                        handoff_reasons=["Urgent safety report"])
    if outcome == "do_not_call" or d.intent == "do_not_call":
        return Decision(status="on_hold", slot_action="keep",
                        reason="Asked not to be called again; number blocked, visit neither confirmed nor cancelled.",
                        handoff_reasons=["Do not phone. Decide what happens to the visit"])
    if outcome == "no_answer":
        return Decision(status="on_hold", slot_action="keep", reason="No answer after 2 calls; visit not confirmed.",
                        handoff_reasons=["Could not reach the customer"])
    if outcome == "wrong_key":
        return Decision(status="on_hold", slot_action="keep", reason="No valid key after 3 tries; visit not confirmed.",
                        handoff_reasons=["Customer could not use the key menu"])

    questions = [f"Unanswered question: {q}" for q in unanswered]
    if outcome == "cancel" or d.intent == "cancel":
        return Decision(status="cancelled", slot_action="free", reason="Customer cancelled; slot freed.",
                        handoff_reasons=questions)
    if d.other_day:
        return Decision(status="released", slot_action="free", reason="Wants another day; tomorrow's slot freed.",
                        handoff_reasons=["Rebook on another day", *questions])
    if d.slot_is_vague:
        return Decision(status="on_hold", slot_action="keep", reason="Preferred time is unclear; old slot kept until a human checks.",
                        handoff_reasons=["Preferred time is unclear", *questions])
    if wanted and wanted != booked_slot:
        if wanted in open_slots:
            return Decision(status="rescheduled", slot_action="move", new_slot=wanted,
                            reason=f"Moved from {SLOTS[booked_slot]} to {SLOTS[wanted]} at the customer's request.",
                            handoff_reasons=questions)
        return Decision(status="on_hold", slot_action="keep", reason=f"Wants {SLOTS[wanted]}, which is full; old slot kept.",
                        handoff_reasons=["Requested slot is full and no alternative was accepted", *questions])
    if d.intent == "not_home":
        return Decision(status="released", slot_action="free", reason="Will not be home after confirming; slot freed.",
                        handoff_reasons=["Rebook the visit", *questions])
    if outcome == "reschedule" and wanted is None:
        return Decision(status="on_hold", slot_action="keep", reason="Asked to reschedule but gave no time; old slot kept.",
                        handoff_reasons=["No new time given", *questions])
    reason = f"Customer confirmed {SLOTS[booked_slot]}."
    if unanswered:
        reason = f"Customer confirmed {SLOTS[booked_slot]}; a question needs a human answer."
    return Decision(status="confirmed", slot_action="keep", reason=reason, handoff_reasons=questions)


def decision_agent(state: CallState, runtime: Runtime[Services]) -> dict:
    services, visit, line = runtime.context, state["visit"], runtime.context.line
    details = CallDetails(**state.get("details") or {})
    decision = decide(state["outcome"], details, state.get("unanswered", []), visit["slot_id"], services.pg.open_slots())

    if decision.slot_action == "move" and services.pg.book(visit["id"], decision.new_slot) is None:
        # slot was taken during the call
        decision = Decision(status="on_hold", slot_action="keep", reason="Requested slot was just taken; old slot kept.",
                            handoff_reasons=["Slot was taken during the call"])
    if decision.slot_action == "free":
        services.pg.free_slot(visit["id"])
    if state["outcome"] == "do_not_call" or details.intent == "do_not_call":
        services.pg.set_do_not_call(visit["customer_id"])
    services.pg.update_visit(visit["id"], decision.status, decision.reason, details.problem, details.landmark)

    if decision.status in ("confirmed", "rescheduled"):
        line.say(message(decision.status, visit["language"], slot=decision.new_slot or visit["slot_id"]))
    return {"decision": decision.model_dump(), "turns": list(line.turns)}


def route_after_decision(state: CallState) -> str:
    return "human_handoff" if state["decision"]["handoff_reasons"] else "save_call"


def human_handoff(state: CallState, runtime: Runtime[Services]) -> dict:
    line, details = runtime.context.line, state.get("details") or {}
    already_told = (state["outcome"] in ("no_answer", "wrong_key", "do_not_call", "urgent") or details.get("urgent")
                    or details.get("intent") == "do_not_call" or state.get("unanswered"))
    if not already_told:
        line.say(message("handoff", state["visit"]["language"]))
    return {"turns": list(line.turns)}


def offer_slot(services: Services, entry: dict, slot: str, line: Line, call_id: str) -> tuple[str, str]:
    lang, pg = entry["language"], services.pg
    offer = message("waitlist", lang, slot=slot, customer=entry["customer"], appliance=entry["appliance"])
    answer = dial(line, pg, call_id, entry["customer_id"], None, prompt=offer, retry_prompt=offer,
                  valid_keys={"1": "accept", "2": "decline"})
    if answer == "accept":
        reason = f"First in line who can take {SLOTS[slot]}, and accepted by phone."
        if pg.assign_waiting(entry, slot, reason):
            line.say(message("waitlist_yes", lang, slot=slot))
            return "assigned", reason
        answer = "slot was just taken"
    if answer == "do_not_call":
        pg.set_do_not_call(entry["customer_id"])
    if answer != "no_answer":
        line.say(message(answer if answer in ("do_not_call", "urgent") else "waitlist_no", lang))
    return "waiting", f"Offered {SLOTS[slot]}; result: {answer.replace('_', ' ')}."


def fill_open_slots(services: Services, make_line) -> list[str]:
    # first come first served, each person has to accept on the phone
    log = []
    for entry in services.pg.waiting():
        call_id = f"waiting-{entry['id']}-{uuid.uuid4().hex[:6]}"
        options = [s for s in services.pg.open_slots() if s in entry["acceptable_slots"]]
        if options:
            line = make_line(entry["id"])
            status, reason = offer_slot(services, entry, options[0], line, call_id)
            services.mongo.save_transcript(call_id, {"id": None, "customer": entry["customer"]}, line.turns, None)
        else:
            status, reason = "waiting", "No open slot matches the times they can take."
        urgent = "urgent" in reason
        services.mongo.save_decision(call_id, {
            "waiting_id": entry["id"], "customer": entry["customer"], "status": status, "reason": reason,
            "handoff": {"needed": urgent, "status": "open", "priority": "1-urgent" if urgent else "2-normal",
                        "reasons": ["Urgent safety report"] if urgent else []}})
        log.append(f"{entry['customer']}: {status}. {reason}")
    return log
