"""Text eligibility shared by radio inference and offline evaluation."""

import re

_NON_SPEECH_MARKERS = re.compile(
    r"(?:(?:noise|background noise|static|radio static|silence|no speech|no audio|"
    r"blank audio|inaudible|unintelligible)(?: |$))+"
)


def is_usable_radio_text(text: object) -> bool:
    """Accept text with content beyond explicit non-speech markers.

    Match only complete marker sequences, including repeated markers. Short
    calls and repeated speech stay eligible and retain their original text.
    """
    if not isinstance(text, str):
        return False
    normalized = re.sub(r"[\W_]+", " ", text.casefold()).strip()
    return bool(normalized) and _NON_SPEECH_MARKERS.fullmatch(normalized) is None
