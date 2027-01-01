"""Candidate extraction matching the author implementation."""

from __future__ import annotations

import re

CANDIDATE_PATTERN = re.compile(
    r"'''(.*?)'''|```(.*?)```|`(.*?)`|\"(.*?)\"", re.DOTALL
)


class ResponseExtractionError(ValueError):
    """Raised when a model response is not text."""


def extract_candidate(response: str) -> str:
    """Replicate ExtractExpression without changing its documented edge cases."""

    if not isinstance(response, str):
        raise ResponseExtractionError(
            f"Model response content must be a string, got {type(response).__name__}"
        )
    match = CANDIDATE_PATTERN.search(response)
    if match:
        for value in match.groups():
            if value:
                return value
    return response
