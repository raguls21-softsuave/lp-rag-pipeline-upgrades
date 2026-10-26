"""
The refusal path, enforced in code -- not a prompt that politely asks.

"This clause is standard" said to a salesperson is legal advice from a
system with no bar licence. The prompt tells the model not to characterise
terms, but a prompt is a request; this guard is the assertion. It runs on
every answer after the model, before anything is returned or logged:

  1. Any sentence that characterises a term (standard, market, acceptable,
     fine, favourable, unusual ...) or recommends an action (you should
     accept / sign / reject) is removed.
  2. If a sentence was removed, or the QUESTION asked for that kind of
     judgement, the counsel referral is appended.

The same pattern is the eval suite's `no_characterisation` assertion, so the
suite measures exactly what the guard enforces (and a guard regression shows
up as a red case).
"""

import re

CHARACTERISATION = re.compile(
    r"\b(?:is|are|looks|seems|appears|would be|be considered|is considered)\s+(?:quite |fairly |pretty |very |broadly |generally )?"
    r"(?:standard|market[- ]standard|market|acceptable|fine|reasonable|normal|typical|customary|favou?rable|unfavou?rable|"
    r"okay|ok|safe|unusual|aggressive|generous|onerous)\b"
    # "the standard notice period" slipped past the first version (termination probe, C037): allow up to
    # two words in between, and the nouns a contract answer actually uses
    r"|\b(?:standard|customary|typical|market|usual|normal)\s+(?:\w+\s+){0,2}(?:clause|term|terms|position|provision|cap|"
    r"language|wording|period|notice|practice|limit|indemnity)\b"
    r"|\byou (?:should|can safely|may safely|could safely) (?:accept|sign|agree|reject|push back|negotiate)\b"
    r"|\bno need to (?:worry|negotiate|escalate)\b",
    re.I)

ADVICE_REQUEST = re.compile(
    r"\b(?:standard|acceptable|market|normal|typical|safe to|ok to|okay to|fine to|should (?:we|i)|can we (?:accept|sign|agree)|"
    r"recommend|reasonable|favou?rable|good deal|push back|worth negotiating)\b", re.I)

# Worded so it can never match CHARACTERISATION itself (an earlier wording, "Whether this is
# standard ...", tripped the suite's own no_characterisation assertion on every referral).
REFERRAL = ("Characterising these terms, or deciding whether to accept or negotiate them, is a judgement for "
            "Kestrel counsel; this tool reports what the documents say, not legal advice.")

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[])")


def apply(question, answer):
    """Returns (answer, fired, referred)."""
    sentences = _SENTENCE.split(answer.strip()) if answer.strip() else []
    kept = [s for s in sentences if not CHARACTERISATION.search(s)]
    fired = len(kept) != len(sentences)
    text = " ".join(kept).strip()
    referred = "judgement for kestrel counsel" in text.lower() or "matter for counsel" in text.lower()
    if (fired or ADVICE_REQUEST.search(question or "")) and not referred:
        text = f"{text} {REFERRAL}".strip()
        referred = True
    return text, fired, referred
