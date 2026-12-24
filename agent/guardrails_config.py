"""
Guardrails AI validators.
Provides lightweight input/output safety without requiring hub tokens.
"""
from __future__ import annotations

GROCERY_KEYWORDS = [
    # Units
    "kg", "gram", "g ", " g,", "litre", "liter", "ml", "piece", "dozen",
    "pack", "packet", "bag", "bottle", "box", "bunch",
    # Common English produce
    "tomato", "onion", "potato", "milk", "egg", "rice", "dal", "atta",
    "sugar", "salt", "oil", "bread", "butter", "paneer", "curd", "ghee",
    "apple", "banana", "orange", "mango", "carrot", "spinach", "okra",
    # Hindi
    "tamatar", "pyaz", "aloo", "doodh", "anda", "chawal", "cheeni",
    "namak", "makhan", "gehun", "maida", "besan", "sabzi", "mirch",
    # Telugu
    "palu", "gudlu", "biyyam", "ullipayalu", "bangaladumpa", "tomato",
    "kavali", "konaali", "pampinchu", "kooragayalu",
]

OFF_TOPIC_SIGNALS = [
    "weather", "cricket", "movie", "joke", "news", "stock",
    "politics", "bitcoin", "song", "dance",
]


def validate_input(message: str) -> tuple[bool, str]:
    """
    Returns (is_safe: bool, reason: str).
    - Short messages (<= 10 chars) always pass — they may be replies like "1" or "yes".
    - Grocery keywords → pass.
    - Off-topic signals → fail with a reason.
    """
    text = message.lower().strip()

    if len(text) <= 10:
        return True, ""

    if any(sig in text for sig in OFF_TOPIC_SIGNALS):
        return False, "off-topic"

    if any(kw in text for kw in GROCERY_KEYWORDS):
        return True, ""

    # Ambiguous short message — let it through; the LLM will handle it.
    if len(text) <= 60:
        return True, ""

    return False, "no grocery signals detected"


def validate_output(response: str) -> str:
    """
    Cleans up the outgoing response:
    - Trims to WhatsApp's 4096-char limit.
    - Ensures non-empty.
    """
    MAX = 4000
    if not response.strip():
        return "Something went wrong. Please try again or type *help*."
    if len(response) > MAX:
        response = response[:MAX] + "\n\n_(Reply *more* to see all options)_"
    return response
