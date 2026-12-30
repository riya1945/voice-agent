import json

import pytest
from langchain_core.language_models import FakeListChatModel
from langchain_core.output_parsers import PydanticOutputParser

from app.config import ROOT
from app.graph import call_visit
from app.line import ScriptedCustomer
from app.llm import build_chains
from app.schemas import CallDetails


class FakeModel(FakeListChatModel):
    def with_structured_output(self, schema, **kwargs):
        return self | PydanticOutputParser(pydantic_object=schema)


def test_model_output_drives_the_graph(services):
    reply = CallDetails(problem="Not cooling", landmark="Near temple", preferred_slot="16-18", language="mixed")
    services.extract_chain, _ = build_chains(FakeModel(responses=[reply.model_dump_json()]))
    customer = ScriptedCustomer({"keys": ["3"], "problem": ["AC thanda nahi karta, temple ke paas, shaam 4 baje ke baad aana"]})
    result = call_visit(services, 4, customer, show=False)
    assert result["decision"]["status"] == "rescheduled" and result["decision"]["new_slot"] == "16-18"
    assert sum(t["speaker"] == "customer" for t in result["turns"]) == 2


def test_bad_json_from_the_model_goes_to_a_human(services):
    services.extract_chain, _ = build_chains(FakeModel(responses=["sorry, I cannot do that"]))
    result = call_visit(services, 4, ScriptedCustomer({"keys": ["3"], "problem": ["not cooling"]}), show=False)
    assert result["decision"]["handoff_reasons"] == ["Technical failure"]


@pytest.mark.parametrize("question, found", [
    ("Is there a warranty on repairs?", True), ("What does AC gas refilling cost?", True),
    ("How much will the repair cost?", False), ("Do you repair televisions?", False)])
def test_faq(services, question, found):
    assert services.faq.answer(question).found is found


def test_training_samples_match_the_schema():
    lines = (ROOT / "samples/training_samples.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 10
    for line in lines:
        system, user, assistant = json.loads(line)["messages"]
        assert (system["role"], user["role"], assistant["role"]) == ("system", "user", "assistant")
        answer = json.loads(assistant["content"])
        assert CallDetails(**answer).model_dump() == answer
