from dataclasses import dataclass
from typing import Any, Literal, TypedDict

from app.line import Line
from app.rag import FaqAgent
from app.store_mongo import MongoStore
from app.store_pg import PgStore

CallOutcome = Literal["confirm", "cancel", "reschedule", "no_answer", "wrong_key", "do_not_call", "urgent"]


class CallState(TypedDict, total=False):
    call_id: str
    visit: dict
    outcome: CallOutcome
    details: dict
    unanswered: list[str]
    decision: dict
    turns: list[dict]


@dataclass
class Services:
    pg: PgStore
    mongo: MongoStore
    extract_chain: Any
    faq: FaqAgent
    line: Line | None = None
