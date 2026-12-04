"""Synthetic phrases with the truth each one must produce. Voices are macOS `say` voices.

`kind` says what is scored: a quantity (grams or pieces) with a part, or a confirmation phrase.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Phrase:
    id: str
    voice: str
    text: str
    kind: str  # "quantity" or "confirm"
    qty: int | None = None  # grams or pieces
    unit: str | None = None  # "g" or "pc"
    part_id: str | None = None


AMAN = "Aman (English (India))"

PHRASES: tuple[Phrase, ...] = (
    Phrase("en_gas_2_5", AMAN, "Add two point five kilos of R410A gas", "quantity", 2500, "g",
           "RF-410A"),
    Phrase("en_gas_2", AMAN, "Add two kilos of R410A gas", "quantity", 2000, "g", "RF-410A"),
    Phrase("en_gas_500g", AMAN, "Add five hundred grams of gas", "quantity", 500, "g", "RF-410A"),
    Phrase("hr_teen_nahi_do", AMAN, "teen nahi, do kilo R410A gas lagao", "quantity", 2000, "g",
           "RF-410A"),
    Phrase("hr_valve", AMAN, "ek expansion valve badalna hai", "quantity", 1, "pc", "EV-01"),
    Phrase("hr_transducer", AMAN, "do pressure transducer badalne hain", "quantity", 2, "pc",
           "PT-01"),
    Phrase("hi_teen_kilo", "Lekha", "तीन किलो गैस लगेगी", "quantity", 3000, "g", "RF-410A"),
    Phrase("hi_dhai_kilo", "Lekha", "ढाई किलो गैस लगेगी", "quantity", 2500, "g", "RF-410A"),
    Phrase("te_rendu_kilo", "Geeta", "రెండు కిలోల గ్యాస్ కావాలి", "quantity", 2000, "g",
           "RF-410A"),
    Phrase("te_okatinnara", "Geeta", "ఒకటిన్నర కిలో గ్యాస్ కావాలి", "quantity", 1500, "g",
           "RF-410A"),
    # Held out: the vocabulary variant in live.py never lists these words.
    Phrase("hi_saadhe_teen", "Lekha", "साढ़े तीन किलो गैस लगेगी", "quantity", 3500, "g",
           "RF-410A"),
    Phrase("hi_sawa_do", "Lekha", "सवा दो किलो गैस लगेगी", "quantity", 2250, "g", "RF-410A"),
    Phrase("en_gas_1_5", AMAN, "Add one and a half kilos of gas", "quantity", 1500, "g",
           "RF-410A"),
    Phrase("confirm_hi", AMAN, "haan confirm", "confirm"),
    Phrase("confirm_te", "Geeta", "అవును కన్ఫర్మ్", "confirm"),
    Phrase("confirm_en", AMAN, "yes confirm", "confirm"),
)

# Other speakers for the crowd babble. Never scored. Different voices and texts from the above.
BABBLE_LINES: tuple[tuple[str, str], ...] = (
    (AMAN, "the chiller is running at full load since morning and the pressure keeps going up"),
    ("Rishi", "bhai yaha pe valve ka kaam hua kya kal shaam tak chahiye tha"),
    ("Tara", "please check the cooling tower fan and tell me if the vibration is still there"),
    ("Lekha", "यह पंप बहुत आवाज़ कर रहा है कोई देखो तो"),
    ("Geeta", "ఆ పైపు దగ్గర లీక్ ఉంది ఒకసారి చూడండి"),
    ("Rishi", "haan haan theek hai ho jayega aap tension mat lo"),
)
