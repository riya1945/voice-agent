import pytest

from app.graph import build_day_graph, call_visit
from app.line import ScriptedCustomer, scripted_customers

SCRIPTS, _ = scripted_customers()


def play(services, visit_id, **script):
    result = call_visit(services, visit_id, ScriptedCustomer(script or SCRIPTS[visit_id]), show=False)
    return result, services.pg.visit(visit_id)


def events(services, visit_id):
    return [r["event"] for r in services.pg.conn.execute(
        "SELECT event FROM call_responses WHERE visit_id = %s ORDER BY id", (visit_id,))]


def test_case_1_wrong_key_then_recovers(services):
    _, visit = play(services, 1)
    assert visit["status"] == "confirmed"
    assert events(services, 1) == ["wrong_key", "key"]


def test_case_1_only_wrong_keys_goes_to_human(services):
    result, visit = play(services, 1, keys=["7", "7", "9"])
    assert visit["status"] == "on_hold" and result["decision"]["handoff_reasons"]


def test_case_2_no_answer(services):
    result, visit = play(services, 2)
    assert visit["status"] == "on_hold" and visit["slot_id"] == "09-11"
    assert events(services, 2) == ["no_answer", "no_answer"]
    assert result["decision"]["handoff_reasons"]


def test_case_3_not_home_after_confirming(services):
    result, visit = play(services, 3)
    assert visit["status"] == "released" and visit["slot_id"] is None
    assert result["decision"]["handoff_reasons"] == ["Rebook the visit"]


def test_case_3_accepts_another_time(services):
    _, visit = play(services, 3, keys=["1"], problem=["Actually, I will not be home"], new_time=["4 to 6 pm is fine"])
    assert visit["status"] == "rescheduled" and visit["slot_id"] == "16-18"


def test_case_4_vague_time_is_not_guessed(services):
    result, visit = play(services, 4)
    assert result["details"]["preferred_slot"] is None and result["details"]["slot_is_vague"]
    assert visit["status"] == "on_hold" and visit["slot_id"] == "11-13"


def test_case_5_full_slot_offers_alternative(services):
    result, visit = play(services, 5)
    assert any("already full" in t["text"] for t in result["turns"])
    assert visit["status"] == "rescheduled" and visit["slot_id"] == "16-18"


def test_case_5_no_alternative_accepted(services):
    script = {**SCRIPTS[5], "slot_full": ["No, only 2 to 4 pm"]}
    result, visit = play(services, 5, **script)
    assert visit["status"] == "on_hold" and visit["slot_id"] == "11-13"
    assert result["decision"]["handoff_reasons"]


def test_case_6_burning_smell_is_urgent(services):
    result, visit = play(services, 6)
    assert result["decision"]["priority"] == "1-urgent" and visit["status"] == "on_hold"
    assert "stop using the appliance" in result["turns"][-1]["text"]


def test_case_6_does_not_need_the_model(services):
    services.extract_chain = None
    result, _ = play(services, 6)
    assert result["decision"]["priority"] == "1-urgent"


def test_case_7_unknown_price_goes_to_human_but_visit_stays(services):
    result, visit = play(services, 7)
    assert visit["status"] == "confirmed"
    assert result["unanswered"] == ["How much will the repair cost?"]
    assert services.mongo.human_cases()[0]["visit_id"] == 7


def test_case_8_do_not_call_is_remembered(services):
    _, visit = play(services, 8)
    assert visit["do_not_call"] and visit["status"] == "on_hold"
    services.pg.conn.execute("UPDATE visits SET status = 'booked' WHERE id = 8")
    assert 8 not in services.pg.visit_ids()  # never called again, even if rebooked


@pytest.mark.parametrize("reply", ["फ्रिज से जलने की बदबू आ रही है", "fridge se dhuan aa raha hai", "I see sparks near the plug"])
def test_urgent_in_hindi_hinglish_and_english(services, reply):
    result, _ = play(services, 6, keys=["1"], problem=[reply])
    assert result["decision"]["priority"] == "1-urgent"


def test_model_failure_reaches_a_human_and_day_continues(services):
    services.extract_chain = None
    result, visit = play(services, 1)
    assert visit["status"] == "on_hold" and "Technical failure" in visit["reason"]
    assert services.mongo.human_cases()[0]["visit_id"] == 1
    _, visit = play(services, 9)
    assert visit["status"] == "cancelled"


def test_whole_day(services):
    build_day_graph(show=False).invoke({}, context=services, config={"recursion_limit": 50})
    schedule = services.pg.schedule()
    taken = [(r["technician"], r["slot"]) for r in schedule]
    assert len(taken) == len(set(taken))
    assert [r["customer"] for r in schedule if r["source"] == "waiting_list"] == ["Tarun Gupta", "Anita Joshi"]
    assert all(r["reason"] for r in schedule)
    assert services.mongo.db.decision_logs.count_documents({}) == 14  # 10 visits + 4 waiting customers
    assert services.mongo.human_cases()[0]["visit_id"] == 6  # most urgent first
