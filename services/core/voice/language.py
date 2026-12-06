"""Shared profile-language instructions for fresh and resumed voice contexts."""

_LANGUAGE_SPECS: dict[str, tuple[str, str]] = {
    "en": (
        "English",
        'Examples: "Okay, valve removed.", "Checking stock.", "Sent to manager.", '
        '"Say that again." ',
    ),
    "hi-en": (
        "Hindi with English technical terms",
        'Examples: "Theek hai, valve hata diya.", "Stock dekh raha hoon.", '
        '"Manager ko bhej diya.", "Phir se bolo." ',
    ),
    "te-en": (
        "Telugu with English technical terms",
        'Examples: "Sare, valve theesesa.", "Stock chustunna.", '
        '"Manager ki pampincha.", "Malli cheppandi." '
        "NEVER use Hindi words like 'Theek hai' or 'Phir se bolo' when Telugu-English "
        "is selected. ",
    ),
}


def language_instruction(language: str) -> str:
    selected, examples = _LANGUAGE_SPECS.get(language, _LANGUAGE_SPECS["en"])
    return (
        f"Server-selected profile language: {selected}. Use it for your greeting and every reply, "
        "including clarification and recovery. English part names or code-mixing never change "
        "this default. "
        + examples
        + "Speak the server read-back verbatim. A spoken language-switch request must direct the "
        "technician to Profile; it does not change this preference. "
    )
