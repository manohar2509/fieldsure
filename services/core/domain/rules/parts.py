"""Turn a spoken part name into candidate parts.

`match_part` is pure. Only an exact alias, part id or part name resolves. Anything looser is a
question for the technician, never a guess. `workflows.parts.resolve_part` loads the data and
calls it.
"""
from __future__ import annotations

import unicodedata
from collections.abc import Iterable, Mapping

from services.core.domain.results import PartInfo, ResolveResult


def _is_word_char(ch: str) -> bool:
    # Letters, combining marks (Hindi and Telugu vowel signs are marks) and numbers stay.
    return unicodedata.category(ch)[0] in "LMN"


def normalise(spoken: str) -> str:
    """Lower case, punctuation to spaces, single spaces. Keeps Hindi and Telugu words whole."""
    kept = "".join(ch if _is_word_char(ch) else " " for ch in spoken.casefold())
    return " ".join(kept.split())


def _exact_names(
    parts: Mapping[str, PartInfo], aliases: Iterable[tuple[str, str]]
) -> dict[str, set[str]]:
    names: dict[str, set[str]] = {}
    for alias, part_id in aliases:
        names.setdefault(normalise(alias), set()).add(part_id)
    for part in parts.values():
        names.setdefault(normalise(part.part_id), set()).add(part.part_id)
        names.setdefault(normalise(part.name), set()).add(part.part_id)
        names.setdefault(normalise(f"{part.part_id} {part.name}"), set()).add(part.part_id)
        words = part.name.split()
        if words and any(ch.isdigit() for ch in words[0]):
            # "RF-410A refrigerant gas": the catalogue name already starts with R410A.
            names.setdefault(normalise(f"{part.part_id} {' '.join(words[1:])}"), set()).add(
                part.part_id)
    return names


def _close_matches(
    words: set[str], parts: Mapping[str, PartInfo], aliases: Iterable[tuple[str, str]]
) -> set[str]:
    close = {pid for alias, pid in aliases if words <= set(normalise(alias).split())}
    close |= {p.part_id for p in parts.values() if words <= set(normalise(p.name).split())}
    return close


def match_part(
    spoken_name: str,
    parts: Mapping[str, PartInfo],
    aliases: list[tuple[str, str]],
    fitted: set[str] | None = None,
) -> ResolveResult:
    """`fitted` limits matches to parts fitted to the job's equipment. None means no limit."""
    spoken = normalise(spoken_name)
    if not spoken:
        return ResolveResult(status="unknown", message="No part name was given")

    def pick(ids: set[str]) -> list[PartInfo]:
        return [parts[i] for i in sorted(ids) if fitted is None or i in fitted]

    exact = _exact_names(parts, aliases)
    if spoken in exact:
        found = pick(exact[spoken])
        if len(found) == 1:
            return ResolveResult(status="resolved", candidates=found)
        if found:
            return ResolveResult(status="ambiguous", candidates=found,
                                 message="More than one part has that name. Ask which one")
        # A generic catalogue name can describe fitted variants. Never fall back from an
        # explicit SKU: PT-01 must not silently turn into PT-S or PT-D.
        if spoken not in {normalise(pid) for pid in parts}:
            found = pick(_close_matches(set(spoken.split()), parts, aliases))
            if found:
                return ResolveResult(status="ambiguous", candidates=found,
                                     message="Choose the fitted variant, not the generic part")
        return ResolveResult(status="unknown", message="That part is not fitted to this equipment")

    found = pick(_close_matches(set(spoken.split()), parts, aliases))
    if found:
        return ResolveResult(status="ambiguous", candidates=found,
                             message="Ask the technician which part they mean")
    return ResolveResult(status="unknown", message="No matching part. Ask them to say it again")
