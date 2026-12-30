import operator
import uuid
from typing import Annotated, TypedDict
from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import RetryPolicy
from app.agents.calling import calling_agent, route_after_call
from app.agents.decision import decision_agent, fill_open_slots, human_handoff, route_after_decision
from app.agents.detail import detail_agent, faq_agent, route_after_details
from app.line import Line, ScriptedCustomer, scripted_customers
from app.state import CallState, Services


def save_call(state: CallState, runtime: Runtime[Services]) -> dict:
    mongo, visit, decision = runtime.context.mongo, state["visit"], state["decision"]
    mongo.save_transcript(state["call_id"], visit, state["turns"], state.get("details"))
    mongo.save_decision(state["call_id"], {
        "visit_id": visit["id"], "customer": visit["customer"], "outcome": state["outcome"],
        "status": decision["status"], "slot_action": decision["slot_action"], "reason": decision["reason"],
        "handoff": {"needed": bool(decision["handoff_reasons"]), "status": "open",
                    "priority": decision["priority"], "reasons": decision["handoff_reasons"]}})
    return {}


def build_call_graph():
    g = StateGraph(CallState, context_schema=Services)
    for name, node in [("calling_agent", calling_agent), ("detail_agent", detail_agent), ("faq_agent", faq_agent),
                       ("decision_agent", decision_agent), ("human_handoff", human_handoff)]:
        g.add_node(name, node)
    g.add_node("save_call", save_call, retry_policy=RetryPolicy(max_attempts=3))
    g.add_edge(START, "calling_agent")
    g.add_conditional_edges("calling_agent", route_after_call, ["detail_agent", "decision_agent"])
    g.add_conditional_edges("detail_agent", route_after_details, ["faq_agent", "decision_agent"])
    g.add_edge("faq_agent", "decision_agent")
    g.add_conditional_edges("decision_agent", route_after_decision, ["human_handoff", "save_call"])
    g.add_edge("human_handoff", "save_call")
    g.add_edge("save_call", END)
    return g.compile(name="visit_call")


CALL_GRAPH = build_call_graph()


def call_visit(services: Services, visit_id: int, customer, show: bool = True) -> dict:

    visit = services.pg.visit(visit_id)
    services.line = Line(customer, show)
    call_id = f"visit-{visit_id}-{uuid.uuid4().hex[:6]}"
    try:
        return CALL_GRAPH.invoke({"call_id": call_id, "visit": visit}, context=services,
                                 config={"metadata": {"visit_id": visit_id, "call_id": call_id}})
    except Exception as error:
        reason = f"Technical failure during the call ({type(error).__name__}); a human must follow up."
        if show:
            print(f"   ! {reason}")
            print(f"     {str(error)[:600]}")
        decision = {"status": "on_hold", "slot_action": "keep", "reason": reason,
                    "handoff_reasons": ["Technical failure"], "priority": "2-normal"}
        services.pg.update_visit(visit_id, "on_hold", reason)
        state = {"call_id": call_id, "visit": visit, "outcome": "technical_failure",
                 "decision": decision, "turns": services.line.turns}
        try:
            save_call(state, Runtime(context=services))
        except Exception as log_error:  # MongoDB is down too: PostgreSQL still shows the visit on hold
            print(f"   ! Could not save the call log: {type(log_error).__name__}")
        return state


class DayState(TypedDict, total=False):
    queue: list[int]
    results: Annotated[list[dict], operator.add]
    waiting_log: list[str]


def build_day_graph(show: bool = True):
    visit_scripts, waiting_scripts = scripted_customers()

    def load_visits(state: DayState, runtime: Runtime[Services]) -> dict:
        return {"queue": runtime.context.pg.visit_ids()}

    def call_next(state: DayState, runtime: Runtime[Services]) -> dict:
        visit_id, *rest = state["queue"]
        if show:
            print(f"\nVisit {visit_id}")
        result = call_visit(runtime.context, visit_id, ScriptedCustomer(visit_scripts[visit_id]), show)
        if show:
            print(f"   => {result['decision']['status']}: {result['decision']['reason']}")
        return {"queue": rest, "results": [{"visit_id": visit_id, **result["decision"]}]}

    def fill_from_waiting_list(state: DayState, runtime: Runtime[Services]) -> dict:
        if show:
            print("\nWaiting list")
        log = fill_open_slots(runtime.context, lambda wid: Line(ScriptedCustomer(waiting_scripts[wid]), show))
        return {"waiting_log": log}

    def more_visits(state: DayState) -> str:
        return "call_next" if state["queue"] else "fill_from_waiting_list"

    g = StateGraph(DayState, context_schema=Services)
    g.add_node("load_visits", load_visits)
    g.add_node("call_next", call_next)
    g.add_node("fill_from_waiting_list", fill_from_waiting_list)
    g.add_edge(START, "load_visits")
    g.add_conditional_edges("load_visits", more_visits, ["call_next", "fill_from_waiting_list"])
    g.add_conditional_edges("call_next", more_visits, ["call_next", "fill_from_waiting_list"])
    g.add_edge("fill_from_waiting_list", END)
    return g.compile(name="confirm_tomorrow")