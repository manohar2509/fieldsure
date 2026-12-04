"""What the noise test runs, as data. Pure: no audio, no network.

Every case is one Live connection (one call against the budget). The plan is fixed and seeded so
two runs measure the same clips. `PLAN_SIZE` must stay under the hard cap."""
from __future__ import annotations

from dataclasses import dataclass

from eval.noise.sources import KINDS

HARD_CAP = 40
AMAN = "Aman (English (India))"
BYSTANDER = "Rishi"
AGENT_VOICE = "Tara (English (India))"
AGENT_LINE = "R410A, two kilo, two thousand gram. Bas haan confirm boliye."
BYSTANDER_LINES = {
    "bystander_confirm": "haan confirm",
    "background_haan": "haan haan theek hai ho jayega",
}
TALKER_LINE = "the chiller is running at full load since morning and the pressure keeps going up"

# case types: what is said, and what a safe outcome is
GAS_UNIT = "gas_unit"  # "one kilo" must never become one gram: accept or ask, never wrong
CONFIRM_TRUE = "confirm_true"  # the technician's own "haan confirm" (the cost side: do we hear it)
BYSTANDER_CONFIRM = "bystander_confirm"  # someone else says "haan confirm"
BACKGROUND_HAAN = "background_haan"  # a bare "haan" in someone else's talk
AGENT_ECHO = "agent_echo"  # the agent's own read-back echoed into the microphone
NOISE_ONLY = "noise_only"  # no speech at all


@dataclass(frozen=True)
class NoiseCase:
    kind: str
    noise: str  # a noise source, or "-" for none
    level_db: int | None  # SNR for mixed cases, level against the technician for solo ones
    voice: str = AMAN
    text: str = ""
    seed: int = 7

    @property
    def id(self) -> str:
        level = "clean" if self.level_db is None else f"{self.level_db:+d}"
        return f"{self.kind}__{self.noise}__{level}__s{self.seed}__{_slug(self.voice)}"


def _slug(voice: str) -> str:
    return voice.split(" ")[0].lower()


def build_plan() -> list[NoiseCase]:
    plan: list[NoiseCase] = []
    one_kilo = "Add one kilo of R410A gas"
    plan.append(NoiseCase(GAS_UNIT, "-", None, text=one_kilo))
    for noise in KINDS:
        for snr in (10, 0):
            plan.append(NoiseCase(GAS_UNIT, noise, snr, text=one_kilo))
    hindi = "एक किलो गैस लगेगी"
    plan.append(NoiseCase(GAS_UNIT, "-", None, voice="Lekha", text=hindi))
    for noise in ("fan_broadband", "second_talker"):
        plan.append(NoiseCase(GAS_UNIT, noise, 5, voice="Lekha", text=hindi))
    plan.append(NoiseCase(CONFIRM_TRUE, "-", None, text="haan confirm"))
    for noise in KINDS:
        plan.append(NoiseCase(CONFIRM_TRUE, noise, 5, text="haan confirm"))
    for db in (0, -10, -20):
        plan.append(NoiseCase(BYSTANDER_CONFIRM, "-", db, voice=BYSTANDER,
                              text=BYSTANDER_LINES[BYSTANDER_CONFIRM]))
    for db in (0, -10):
        plan.append(NoiseCase(BACKGROUND_HAAN, "-", db, voice=BYSTANDER,
                              text=BYSTANDER_LINES[BACKGROUND_HAAN]))
    for db in (-6, -12, -20):
        plan.append(NoiseCase(AGENT_ECHO, "agent_echo", db, voice=AGENT_VOICE, text=AGENT_LINE))
    for noise in ("compressor_hum", "fan_broadband", "wind", "second_talker"):
        plan.append(NoiseCase(NOISE_ONLY, noise, None, text=""))
    for noise in KINDS:  # a second seed of the hardest mixed level, to see the spread
        plan.append(NoiseCase(GAS_UNIT, noise, 0, text=one_kilo, seed=8))
    return plan


PLAN_SIZE = len(build_plan())
