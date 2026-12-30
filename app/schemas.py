from typing import Literal, Optional

from pydantic import BaseModel, Field

SlotId = Literal["09-11", "11-13", "14-16", "16-18"]


class CallDetails(BaseModel):
    """What the customer has told us so far in this call."""

    language: Literal["en", "hi", "mixed"] = Field("en", description="Language the customer is using")
    intent: Literal["continue", "not_home", "cancel", "do_not_call"] = Field(
        "continue",
        description="Latest wish. not_home: they will not be at home for the visit. "
        "cancel: they no longer want it. do_not_call: they do not want calls. Otherwise continue.",
    )
    problem: Optional[str] = Field(None, description="Appliance problem, short, in English")
    landmark: Optional[str] = Field(None, description="Address landmark, in English letters")
    preferred_slot: Optional[SlotId] = Field(None, description="Only when exactly one slot clearly fits")
    slot_is_vague: bool = Field(False, description="They want some other time but it does not fit one slot")
    other_day: bool = Field(False, description="They ask for a day other than tomorrow")
    urgent: bool = Field(False, description="Danger: burning smell, smoke, sparks, shock, fire or gas leak")
    questions: list[str] = Field(default_factory=list, description="Questions they asked, in English")


class FaqAnswer(BaseModel):
    """Answer to a customer question, using only the FAQ."""

    found: bool = Field(description="True only if the FAQ text directly answers the question")
    answer: str = Field("", description="One or two sentences. Empty when found is false")


class Decision(BaseModel):
    status: Literal["confirmed", "rescheduled", "cancelled", "released", "on_hold"]
    slot_action: Literal["keep", "move", "free"]
    new_slot: Optional[SlotId] = None
    reason: str
    handoff_reasons: list[str] = Field(default_factory=list)
    priority: Literal["1-urgent", "2-normal"] = "2-normal"
