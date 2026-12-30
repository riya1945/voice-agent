from langgraph.runtime import Runtime

from app.guards import is_do_not_call, is_urgent
from app.llm import render_conversation
from app.messages import message
from app.schemas import CallDetails
from app.state import CallState, Services


def next_question(d: CallDetails, asked: list[str], outcome: str, booked_slot: str, open_slots: list[str]) -> str | None:
    # next thing to ask, or None when done
    if d.urgent or d.intent in ("cancel", "do_not_call"):
        return None
    if d.intent == "not_home":
        if d.preferred_slot is None and not d.other_day and "new_time" not in asked:
            return "new_time"
    else:
        for topic in ("problem", "landmark"):
            if getattr(d, topic) is None and asked.count(topic) < 2:
                return topic
        slot_question = "slot_confirm" if outcome == "confirm" else "slot_reschedule"
        if d.preferred_slot is None and not d.other_day and slot_question not in asked:
            return slot_question
    if d.slot_is_vague and "slot_clarify" not in asked:
        return "slot_clarify"
    if d.preferred_slot and d.preferred_slot != booked_slot and d.preferred_slot not in open_slots \
            and "slot_full" not in asked:
        return "slot_full"
    return None


SCRIPT_TOPIC = {"slot_confirm": "slot", "slot_reschedule": "slot"}


def detail_agent(state: CallState, runtime: Runtime[Services]) -> dict:
    services, visit = runtime.context, state["visit"]
    line, lang = services.line, visit["language"]
    details, asked, first_turn = CallDetails(language=lang), [], len(line.turns)

    while True:
        open_slots = services.pg.open_slots()
        topic = next_question(details, asked, state["outcome"], visit["slot_id"], open_slots)
        if topic is None:
            break
        options = None
        if topic in ("slot_clarify", "slot_full"):
            options = [s for s in open_slots if s != visit["slot_id"]] or None
            if options is None:
                break
        shown_slot = details.preferred_slot if topic == "slot_full" else visit["slot_id"]
        reply = line.ask(SCRIPT_TOPIC.get(topic, topic),
                         message(topic, lang, slot=shown_slot, options=options, appliance=visit["appliance"]))
        asked.append(topic)
        if reply is None:
            continue

        # these two never wait for the model
        if is_urgent(reply):
            details = details.model_copy(update={"urgent": True, "problem": reply})
            break
        if is_do_not_call(reply):
            details = details.model_copy(update={"intent": "do_not_call"})
            break

        details = services.extract_chain.invoke({
            "appliance": visit["appliance"], "booked_slot": visit["slot_id"],
            "conversation": render_conversation(line.turns[first_turn:])})

    if details.urgent:
        line.say(message("urgent", lang))
    elif details.intent in ("do_not_call", "cancel"):
        line.say(message(details.intent, lang))
    return {"details": details.model_dump(), "turns": list(line.turns)}


def route_after_details(state: CallState) -> str:
    d = CallDetails(**state["details"])
    if d.questions and not d.urgent and d.intent != "do_not_call":
        return "faq_agent"
    return "decision_agent"


def faq_agent(state: CallState, runtime: Runtime[Services]) -> dict:
    services, lang, unanswered = runtime.context, state["visit"]["language"], []
    for question in state["details"]["questions"]:
        result = services.faq.answer(question, lang)
        if result.found:
            services.line.say(result.answer)
        else:
            services.line.say(message("no_answer_in_faq", lang))
            unanswered.append(question)
    return {"unanswered": unanswered, "turns": list(services.line.turns)}
