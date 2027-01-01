"""Faithful prompt construction from paper Listing 1.5 and author source."""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = REPO_ROOT / "prompts" / "paper_prompt_v1.json"
_PAYLOAD = json.loads(PROMPT_PATH.read_text(encoding="utf-8"))

PROMPT_VERSION = str(_PAYLOAD["version"])
SYSTEM_PROMPT = str(_PAYLOAD["system"])
USER_SUFFIX = str(_PAYLOAD["user_suffix"])
BUGGY_COMMENT = " //buggy line\n"


class PromptConstructionError(ValueError):
    """Raised when a source line cannot be marked or replaced."""


def mark_buggy_line(
    source_text: str, line_number: int, newline: str | None = None
) -> str:
    """Replicate UtilsString.MarkBuggyLine, including its newline behavior.

    The author appends ``" //buggy line\\n"`` before joining the lines. This
    intentionally preserves the resulting extra line break rather than silently
    "fixing" the baseline prompt.
    """

    if line_number < 1:
        raise PromptConstructionError(f"Line number must be positive: {line_number}")
    lines = source_text.splitlines()
    if line_number > len(lines):
        raise PromptConstructionError(
            f"Line number {line_number} exceeds source line count {len(lines)}"
        )
    lines[line_number - 1] = lines[line_number - 1].rstrip("\r\n") + BUGGY_COMMENT
    return (newline or os.linesep).join(lines)


def build_user_prompt(marked_source: str) -> str:
    """Build the paper's user message: marked code plus fixed-line suffix."""

    return marked_source + USER_SUFFIX


def replace_line(
    source_text: str, line_number: int, candidate: str, newline: str | None = None
) -> str:
    """Replicate UtilsString.ReplaceLineAndGetContent."""

    if line_number < 1:
        raise PromptConstructionError(f"Line number must be positive: {line_number}")
    lines = source_text.splitlines()
    if line_number > len(lines):
        raise PromptConstructionError(
            f"Line number {line_number} exceeds source line count {len(lines)}"
        )
    lines[line_number - 1] = candidate
    return (newline or os.linesep).join(lines)


def parse_suspicious_lines(text: str) -> list[int]:
    """Parse the semicolon-separated suspicious lines emitted by member B."""

    values = [int(value) for value in re.findall(r"\d+", text)]
    return list(dict.fromkeys(value for value in values if value > 0))


def load_suspicious_lines(path: Path) -> list[int]:
    return parse_suspicious_lines(Path(path).read_text(encoding="utf-8-sig"))


def parse_line_numbers(values: Iterable[str | int]) -> list[int]:
    parsed: list[int] = []
    for value in values:
        text = str(value)
        if not re.fullmatch(r"\s*\d+(?:\s*[,;]\s*\d+)*\s*", text):
            raise PromptConstructionError(f"Invalid suspicious line value: {value!r}")
        parsed.extend(parse_suspicious_lines(text))
    return list(dict.fromkeys(parsed))
