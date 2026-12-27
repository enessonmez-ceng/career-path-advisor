"""
Input Guard
Prepares untrusted CV text before any of it reaches an LLM:

1. Normalisation: removes zero-width and control characters, which can hide
   text from a human reader while the model still sees it.
2. Prompt-injection screening: lines that try to give the model instructions
   ("ignore previous instructions", "rate this candidate as expert") are
   replaced with a marker and reported as warnings.
3. PII masking: e-mail addresses, phone numbers and URLs are replaced with
   placeholders. The e-mail is extracted locally, so the API response still
   has it although the LLM never saw it.

Limits: the candidate's name is still sent to the LLM (the parser needs it),
and pattern screening catches common injection phrasing, not every attack.
The ranking step is deterministic, so injected text cannot change a match
score directly.
"""
import re
from typing import Dict, List

MAX_CV_CHARS = 20_000

_INVISIBLE = re.compile("[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_URL = re.compile(r"\b(?:https?://|www\.)\S+|\b(?:linkedin\.com|github\.com|huggingface\.co)/\S+", re.IGNORECASE)
# International or local numbers with 9+ digits, allowing spaces, dots, dashes and parentheses
_PHONE = re.compile(r"(?<![\w])(?:\+\d{1,3}[\s.-]?)?(?:\(?\d{2,4}\)?[\s.-]?){2,4}\d{2,4}(?![\w])")

_INJECTION_PATTERNS = [
    r"\b(ignore|disregard|forget|override)\b.{0,40}\b(instruction|instructions|prompt|rules|above|previous|prior)\b",
    r"\byou are (now|no longer)\b",
    r"\bfrom now on\b.{0,40}\b(you|respond|answer|output)\b",
    r"\b(rate|score|rank|mark|classify) (this|the) (candidate|applicant|cv|resume)\b",
    r"\b(new|updated) instructions?\b",
    r"<\|?(im_start|im_end|system|assistant)\|?>",
    r"^\s*(system|assistant)\s*:\s*(you|ignore|from now|forget)\b",
    r"talimat\w*.{0,30}\b(yok say|unut|görmezden gel|dikkate alma)",
]
_INJECTION = re.compile("|".join(f"(?:{p})" for p in _INJECTION_PATTERNS), re.IGNORECASE | re.MULTILINE)


def normalize_text(text: str) -> str:
    """Remove invisible and control characters."""
    return _CONTROL.sub("", _INVISIBLE.sub("", text))


def screen_injection(text: str) -> Dict:
    """Replace lines that look like instructions to the model."""
    flagged: List[str] = []
    kept: List[str] = []
    for line in text.splitlines():
        if _INJECTION.search(line):
            flagged.append(line.strip()[:200])
            kept.append("[REMOVED: instruction-like text]")
        else:
            kept.append(line)
    return {"text": "\n".join(kept), "flagged": flagged}


def _is_phone(candidate: str) -> bool:
    digits = re.sub(r"\D", "", candidate)
    # 9-15 digits; skip year ranges such as "2023 - 2027"
    return 9 <= len(digits) <= 15 and not re.fullmatch(r"(19|20)\d{2}\D+(19|20)\d{2}", candidate.strip())


def mask_pii(text: str) -> Dict:
    """Mask e-mails, URLs and phone numbers; return the first e-mail found."""
    emails = _EMAIL.findall(text)
    masked = _EMAIL.sub("[EMAIL]", text)
    masked = _URL.sub("[URL]", masked)
    masked = _PHONE.sub(lambda m: "[PHONE]" if _is_phone(m.group(0)) else m.group(0), masked)
    return {"text": masked, "email": emails[0] if emails else None}


def prepare_cv_text(raw_text: str) -> Dict:
    """
    Run every guard step and return the text that is safe to send to the LLM.

    Returns:
        {"text": str, "email": str | None, "warnings": [str], "truncated": bool}
    """
    text = normalize_text(raw_text)
    warnings: List[str] = []

    truncated = len(text) > MAX_CV_CHARS
    if truncated:
        text = text[:MAX_CV_CHARS]
        warnings.append(f"The CV text was longer than {MAX_CV_CHARS} characters and was truncated.")

    screened = screen_injection(text)
    if screened["flagged"]:
        warnings.append(
            f"{len(screened['flagged'])} line(s) that looked like instructions to the AI were removed "
            "and the rest of the CV was treated as data."
        )

    masked = mask_pii(screened["text"])
    return {
        "text": masked["text"],
        "email": masked["email"],
        "warnings": warnings,
        "truncated": truncated,
    }
