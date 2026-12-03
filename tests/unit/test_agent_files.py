"""Instruction files for coding agents (AGENTS.md for Codex, CLAUDE.md for Claude Code).

AGENTS.md holds the rules. Every CLAUDE.md only imports its sibling AGENTS.md, so the tools cannot
drift. Codex stops reading instructions at 32 KiB in total along a path, so each path stays well
under that.
"""
import re
from pathlib import Path

import pytest

SKIP = {".git", ".venv", "node_modules", "build", "dist", ".mypy_cache", ".pytest_cache"}
CODEX_LIMIT_BYTES = 32 * 1024
BUDGET_BYTES = 24 * 1024


def agents_files() -> list[Path]:
    return sorted(p for p in Path(".").rglob("AGENTS.md") if not SKIP & set(p.parts))


def test_there_is_a_root_agents_file():
    assert Path("AGENTS.md").read_text().strip()


@pytest.mark.parametrize("agents", agents_files(), ids=str)
def test_each_agents_file_has_a_claude_file_that_only_imports_it(agents):
    claude = agents.with_name("CLAUDE.md")
    assert claude.exists(), f"{claude} is missing"
    assert claude.read_text().splitlines()[0] == "@AGENTS.md"


@pytest.mark.parametrize("agents", agents_files(), ids=str)
def test_instructions_along_a_path_fit_the_codex_limit(agents):
    chain = [agents, *(a / "AGENTS.md" for a in agents.parents if (a / "AGENTS.md").exists())]
    total = sum(p.stat().st_size for p in set(chain))
    assert total <= BUDGET_BYTES < CODEX_LIMIT_BYTES


# Named as things that must not be committed, so they are expected to be absent.
NOT_COMMITTED = {"build/", "dist/", "node_modules/"}
PATH_TOKEN = re.compile(r"^(?:[\w.-]+/)+(?:[\w.-]+\.(?:md|py|toml|yml|sql|ts|tsx|json))?$")


def test_paths_named_in_the_root_file_exist():
    text = Path("AGENTS.md").read_text()
    missing = [
        token for token in re.findall(r"`([^`\s]+)`", text)
        if PATH_TOKEN.match(token) and token not in NOT_COMMITTED and not Path(token).exists()
    ]
    assert missing == []
