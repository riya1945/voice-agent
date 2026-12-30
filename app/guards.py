# checked before the model runs, so safety does not depend on it
import re

URGENT = re.compile(
    r"burn(ing|t)|smok(e|ing)\b|spark|\bfire\b|electric(al)? shock|\bshock\b|current (lag|aa)|gas (leak|smell)|smell of gas"
    r"|\bjal(ne|a|i)\b|\bdhu(a|an|aan)\b|chingari|\baag\b"
    r"|जल(ने|ा|ी)|धुआ|धुएं|चिंगारी|आग (लग|है)|करंट|गैस (लीक|की बदबू|की गंध)",
    re.IGNORECASE,
)
DO_NOT_CALL = re.compile(
    r"(do not|don'?t|never|stop) (ever )?call(ing)?( me)?|remove my number"
    r"|call mat kar|phone mat kar|dobara (call|phone) mat"
    r"|(कॉल|फ़ोन|फोन) मत कर|(कॉल|फ़ोन|फोन) न कर",
    re.IGNORECASE,
)


def is_urgent(text: str) -> bool:
    return bool(URGENT.search(text))


def is_do_not_call(text: str) -> bool:
    return bool(DO_NOT_CALL.search(text))
