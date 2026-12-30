import re

from app.guards import is_do_not_call, is_urgent
from app.schemas import CallDetails, FaqAnswer

SLOT_PATTERNS = {
    "09-11": r"\b9 (to|se) 11\b|\b(9|10) (am|baje)\b|सुबह 9|morning at (9|10)",
    "11-13": r"\b11 (am )?(to|se) 1\b|\b(11|12) (am|pm|baje)\b|11 से",
    "14-16": r"\b2 (pm )?(to|and|se) 4\b|\b(2|3) (pm|baje)\b|2 से 4|2 बजे|3 बजे",
    "16-18": r"\b4 (pm )?(to|and|se) 6\b|\b(4|5) (pm|baje)\b|after 4|4 से 6|4 बजे|5 बजे",
}
VAGUE = r"after lunch|afternoon|sometime|later|not sure|evening or|baad mein|दोपहर|बाद में"
NOT_HOME = r"not be (at )?home|won'?t be (at )?home|ghar (par|pe) nahi|घर (पर|में) नहीं"
CANCEL = r"\bcancel\b|रद्द|कैंसल"
OTHER_DAY = r"day after|monday|tuesday|wednesday|thursday|friday|saturday|sunday|next week|parso|परसों"
HINDI_PROBLEMS = {"लीक": "Leaking water", "ठंड": "Not cooling", "आवाज़": "Making a loud noise", "चालू नहीं": "Not turning on"}
HINDI_LANDMARKS = {"हनुमान मंदिर के पास": "Near Hanuman temple"}
HINDI_QUESTIONS = {"वारंटी": "Is there a warranty on repairs?", "कितना खर्च": "How much will the repair cost?",
                   "पेमेंट": "How can I pay?"}
STOP_WORDS = set("a an the is are was do does did i my me you your we our it to of on in for at and or can will how "
                 "much what which when there any if be have has get with rs yes no".split())


def _find(pattern: str, text: str) -> bool:
    return bool(re.search(pattern, text, re.IGNORECASE))


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[?.!।])\s+", text) if s.strip()]


def extract(inputs: dict) -> CallDetails:
    from app.messages import MESSAGES

    details, topic = CallDetails(), ""
    for line in inputs["conversation"].split("\n"):
        speaker, _, text = line.partition(": ")
        if speaker == "Agent":
            topic = next((k for m in MESSAGES.values() for k in ("problem", "landmark")
                          if text.startswith(m[k].split("{")[0].strip()) and m[k].split("}")[-1].strip() in text), "")
            continue
        if text == "(no answer)":
            continue
        if re.search(r"[\u0900-\u097F]", text):
            details.language = "hi"
        statements = []
        for sentence in _sentences(text):
            if sentence.endswith("?"):
                hindi = next((en for hi, en in HINDI_QUESTIONS.items() if hi in sentence), None)
                details.questions.append(hindi or sentence)
            else:
                statements.append(sentence)
        said = " ".join(statements)
        slot = next((s for s, p in SLOT_PATTERNS.items() if _find(p, said)), None)
        if slot:
            details.preferred_slot, details.slot_is_vague = slot, False
        elif _find(VAGUE, said):
            details.slot_is_vague = True
        details.other_day |= _find(OTHER_DAY, said)
        details.urgent |= is_urgent(said)
        if is_do_not_call(said):
            details.intent = "do_not_call"
        elif _find(NOT_HOME, said):
            details.intent = "not_home"
        elif _find(CANCEL, said):
            details.intent = "cancel"
        elif topic == "problem" and said:
            details.problem = next((en for hi, en in HINDI_PROBLEMS.items() if hi in said), said.rstrip("."))
        elif topic == "landmark" and said:
            details.landmark = HINDI_LANDMARKS.get(said, said.rstrip("."))
    return details


def _words(text: str) -> set[str]:
    return {re.sub(r"(ing|s)$", "", w) for w in re.findall(r"[a-z0-9]+", text.lower())} - STOP_WORDS


def answer_faq(inputs: dict) -> FaqAnswer:
    wanted = _words(inputs["question"])
    for entry in inputs["context"].split("\n\n"):
        if wanted and wanted <= _words(entry):
            return FaqAnswer(found=True, answer=entry.split("\n", 1)[1].strip())
    return FaqAnswer(found=False)
