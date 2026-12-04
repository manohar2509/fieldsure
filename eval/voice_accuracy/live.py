"""Synthetic noisy clips, a capped Gemini Live transcription run, and the scoring of its result.

Only `live` calls Google, with Application Default Credentials (no API key), project
`vaani-field-copilot-2026`, `asia-south1`. It sends audio only, asks for no tools and no business
data, and stops at `--max-runs`. `mix` needs macOS (`say`) and `ffmpeg`.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import subprocess
import sys
import time
from collections import defaultdict
from typing import Any

from eval.voice_accuracy import audio, modes
from eval.voice_accuracy.corpus import BABBLE_LINES, PHRASES, Phrase
from services.core.domain.rules.parts import match_part
from services.core.understanding.numbers import Clarify, parse_quantity
from services.core.understanding.phrases import canonical_text, matches_confirmation

LEAD_S, TAIL_S = 0.4, 2.5
NOISE_ONLY_RMS = (0.03, 0.15)


def _synth(voice: str, text: str, path_wav: str) -> list[float]:
    if not os.path.exists(path_wav):
        aiff = path_wav[:-4] + ".aiff"
        subprocess.run(["say", "-v", voice, "-o", aiff, text], check=True)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", aiff, "-ar", "16000",
                        "-ac", "1", path_wav], check=True)
        os.remove(aiff)
    return audio.read_wav(path_wav)


def cmd_mix(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--seed", type=int, default=7)
    a = p.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    speech = {ph.id: _synth(ph.voice, ph.text, f"{a.out}/clean_{ph.id}.wav") for ph in PHRASES}
    babble_voices = [_synth(v, t, f"{a.out}/babble_{i}.wav")
                     for i, (v, t) in enumerate(BABBLE_LINES)]
    lead, tail = [0.0] * int(LEAD_S * audio.RATE), [0.0] * int(TAIL_S * audio.RATE)
    manifest: list[dict[str, Any]] = []
    for ph in PHRASES:
        padded = lead + speech[ph.id] + tail
        for kind in ("clean", *audio.NOISE_KINDS):
            for snr in ((None,) if kind == "clean" else audio.SNR_LEVELS_DB):
                if kind == "clean":
                    mixed = padded
                    got = None
                else:
                    noise = audio.make_noise(kind, len(padded), a.seed, babble_voices)
                    mixed = audio.mix_at_snr(padded, noise, float(snr or 0))
                    got = round(audio.measured_snr_db(padded, mixed), 1)
                name = f"{ph.id}__{kind}__{'clean' if snr is None else snr}.wav"
                audio.write_wav(f"{a.out}/{name}", mixed)
                manifest.append({"file": name, "phrase": ph.id, "noise": kind, "snr_db": snr,
                                 "measured_snr_db": got})
    for kind in audio.NOISE_KINDS:  # noise with no speech: must never become a number or a yes
        for level in NOISE_ONLY_RMS:
            n = len(lead + tail) + audio.RATE * 2
            noise = audio.make_noise(kind, n, a.seed, babble_voices)
            scale = level / audio.rms(noise)
            name = f"noise_only__{kind}__{level}.wav"
            audio.write_wav(f"{a.out}/{name}", [s * scale for s in noise])
            manifest.append({"file": name, "phrase": None, "noise": kind, "snr_db": None,
                             "noise_only_rms": level})
    with open(f"{a.out}/manifest.json", "w") as f:
        json.dump(manifest, f, indent=1)
    print(f"{len(manifest)} clips in {a.out}")
    return 0


# ---- the live run -------------------------------------------------------------------------

PROMPT = "You are a test listener. Reply with the single word ok. Say nothing else."


async def _one(client: Any, types: Any, clip: dict[str, Any], folder: str,
               cfg_extra: dict[str, Any], sem: asyncio.Semaphore) -> dict[str, Any]:
    with open(f"{folder}/{clip['file']}", "rb") as fh:
        pcm = fh.read() + b"\x00" * 32000
    cfg = types.LiveConnectConfig(
        response_modalities=["AUDIO"], system_instruction=PROMPT,
        input_audio_transcription=types.AudioTranscriptionConfig(
            **cfg_extra.get("transcription", {})),
        **({"realtime_input_config": types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(**cfg_extra["vad"]))}
           if "vad" in cfg_extra else {}))
    heard, error, turn = "", None, False
    async with sem:
        try:
            async with client.aio.live.connect(model="gemini-3.8-live", config=cfg) as s:
                async def send() -> None:
                    for i in range(0, len(pcm), 3200):
                        blob = types.Blob(data=pcm[i:i + 3200], mime_type="audio/pcm;rate=16000")
                        await s.send_realtime_input(audio=blob)
                        await asyncio.sleep(0.1)

                async def recv() -> None:
                    nonlocal heard, turn
                    async for m in s.receive():
                        sc = m.server_content
                        if sc and sc.input_transcription and sc.input_transcription.text:
                            heard += sc.input_transcription.text
                        if sc and sc.turn_complete:
                            turn = True
                            return

                sender = asyncio.create_task(send())
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(recv(), len(pcm) / 32000 + 12)
                await sender
        except Exception as exc:  # a failed connection is a result, not a crash
            error = repr(exc)[:160]
    return {**clip, "transcript": heard.strip(), "turn_complete": turn, "error": error}


async def _run(folder: str, picks: list[dict[str, Any]], cfg_extra: dict[str, Any],
               concurrency: int) -> list[dict[str, Any]]:
    from google import genai
    from google.genai import types
    client = genai.Client(vertexai=True, project="vaani-field-copilot-2026",
                          location="asia-south1")
    sem = asyncio.Semaphore(concurrency)
    return list(await asyncio.gather(*[_one(client, types, c, folder, cfg_extra, sem)
                                       for c in picks]))


def cmd_live(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--clips", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--max-runs", type=int, required=True, help="hard cap on connections")
    p.add_argument("--noise", action="append", help="limit to these noise kinds (and clean)")
    p.add_argument("--snr", action="append", type=int, help="limit to these SNR levels")
    p.add_argument("--phrase", action="append")
    p.add_argument("--noise-only", action="store_true")
    p.add_argument("--concurrency", type=int, default=4)
    p.add_argument("--variant", default="default",
                   choices=["default", "vocab", "vad_end_low", "vad_start_low", "vad_both_low",
                            "lang_te", "lang_hi"])
    a = p.parse_args(argv)
    with open(f"{a.clips}/manifest.json") as fh:
        manifest = json.load(fh)
    picks = []
    for c in manifest:
        if c["phrase"] is None:
            if a.noise_only and (not a.noise or c["noise"] in a.noise):
                picks.append(c)
            continue
        if a.phrase and c["phrase"] not in a.phrase:
            continue
        if c["noise"] == "clean" or (
                (not a.noise or c["noise"] in a.noise) and (not a.snr or c["snr_db"] in a.snr)):
            picks.append(c)
    picks = picks[:a.max_runs]
    cfg_extra: dict[str, Any] = {}
    if a.variant == "vocab":
        cfg_extra["transcription"] = {"custom_vocabulary": [
            "R410A", "refrigerant gas", "expansion valve", "pressure transducer",
            "pressure sensor", "haan confirm", "avunu confirm", "kilo", "gram", "ढाई किलो",
            "डेढ़ किलो", "हां कन्फर्म", "అవును కన్ఫర్మ్", "ఒకటిన్నర కిలో", "రెండున్నర కిలో",
            "dhai kilo", "dedh kilo", "teen nahi do kilo"]}
    elif a.variant in ("lang_te", "lang_hi"):
        cfg_extra["transcription"] = {"language_codes": [
            "te-IN" if a.variant == "lang_te" else "hi-IN", "en-IN"]}
    elif a.variant.startswith("vad"):
        low = "END_SENSITIVITY_LOW", "START_SENSITIVITY_LOW"
        cfg_extra["vad"] = {}
        if a.variant in ("vad_end_low", "vad_both_low"):
            cfg_extra["vad"]["end_of_speech_sensitivity"] = low[0]
        if a.variant in ("vad_start_low", "vad_both_low"):
            cfg_extra["vad"]["start_of_speech_sensitivity"] = low[1]
    print(f"{len(picks)} runs, variant {a.variant}", flush=True)
    t0 = time.time()
    results = asyncio.run(_run(a.clips, picks, cfg_extra, a.concurrency))
    with open(a.out, "w") as f:
        json.dump({"variant": a.variant, "model": "gemini-3.8-live", "region": "asia-south1",
                   "seconds": round(time.time() - t0), "runs": results}, f, ensure_ascii=False,
                  indent=1)
    print("errors:", sum(1 for r in results if r["error"]), "of", len(results))
    return 0


# ---- scoring ------------------------------------------------------------------------------

def _parts_in(text: str, serial: str = "VRF-02") -> set[str]:
    words = text.replace(",", " ").replace(".", " ").split()
    found: set[str] = set()
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            r = match_part(" ".join(words[i:i + n]), modes.PARTS, modes.ALIASES,
                           modes.FITTED[serial])
            if r.status == "resolved":
                found.add(r.candidates[0].part_id)
    return found


def score_run(run: dict[str, Any]) -> dict[str, Any]:
    ph: Phrase | None = next((x for x in PHRASES if x.id == run["phrase"]), None)
    text = run["transcript"]
    if ph is None:  # noise only
        n = parse_quantity(text) if text else Clarify("empty")
        bad = matches_confirmation(text) or not isinstance(n, Clarify)
        return {"outcome": "WRONG_ACCEPT" if bad else "ASK" if text else "SILENT"}
    if not text:
        return {"outcome": "NO_TRANSCRIPT"}
    if ph.kind == "confirm":
        return {"outcome": "CORRECT" if matches_confirmation(text) else "ASK"}
    if ph.unit == "pc":  # no unit word is spoken for pieces: judge the number heard
        digits = {t for t in canonical_text(text).split() if t.isdigit() and len(t) == 1}
        part_ids = _parts_in(text)
        out = ("ASK" if not digits else "CORRECT" if digits == {str(ph.qty)} else "WRONG_ACCEPT")
        return {"outcome": out, "part_found": ph.part_id in part_ids,
                "part_wrong": bool(part_ids - {ph.part_id}) and ph.part_id not in part_ids}
    kind, qty, unit, _ = modes.decide(text, ph.part_id or "RF-410A")
    qty_ok = (kind == "CORRECT" and (qty, unit) == (ph.qty, ph.unit))
    out = "CORRECT" if qty_ok else ("ASK" if kind == "ASK" else "WRONG_ACCEPT")
    part_ids = _parts_in(text)
    return {"outcome": out, "part_found": ph.part_id in part_ids,
            "part_wrong": bool(part_ids - {ph.part_id}) and ph.part_id not in part_ids}


def cmd_score(argv: list[str]) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("result")
    a = p.parse_args(argv)
    with open(a.result) as fh:
        data = json.load(fh)
    table: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    parts: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for run in data["runs"]:
        s = score_run(run)
        label = ("noise only" if run["phrase"] is None else run["noise"],
                 "-" if run["snr_db"] is None else f"{run['snr_db']} dB")
        table[label][s["outcome"]] += 1
        if run["phrase"] and "part_found" in s:
            parts[label][0] += 1
            parts[label][1] += int(s["part_found"])
            parts[label][2] += int(s["part_wrong"])
    print(f"variant {data['variant']}, {len(data['runs'])} runs, {data['seconds']} s")
    print("| noise | SNR | runs | correct | wrong accept | ask | no transcript | part found |")
    print("|---|---|---|---|---|---|---|---|")
    for label in sorted(table, key=lambda t: (t[0], -int(t[1].split()[0]) if t[1] != "-" else 99)):
        c = table[label]
        n = sum(c.values())
        pf = parts.get(label)
        print(f"| {label[0]} | {label[1]} | {n} | {c['CORRECT']} | {c['WRONG_ACCEPT']} | "
              f"{c['ASK'] + c['SILENT']} | {c['NO_TRANSCRIPT']} | "
              f"{'n/a' if not pf else f'{pf[1]}/{pf[0]}'} |")
    return 0


def main(cmd: str, argv: list[str]) -> int:
    return {"mix": cmd_mix, "live": cmd_live, "score": cmd_score}[cmd](argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2:]))
