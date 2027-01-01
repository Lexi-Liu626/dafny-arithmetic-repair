from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.response import (  # noqa: E402
    ResponseExtractionError,
    extract_candidate,
)


class ResponseExtractionTests(unittest.TestCase):
    def test_unwrapped_response_unchanged(self) -> None:
        self.assertEqual(extract_candidate("  return -x;  "), "  return -x;  ")

    def test_double_quotes(self) -> None:
        self.assertEqual(extract_candidate('"return -x;"'), "return -x;")

    def test_single_backticks(self) -> None:
        self.assertEqual(extract_candidate("`return -x;`"), "return -x;")

    def test_triple_backticks_with_language_tag_are_preserved(self) -> None:
        self.assertEqual(
            extract_candidate("```dafny\nreturn -x;\n```"),
            "dafny\nreturn -x;\n",
        )

    def test_first_nonempty_capture_wins(self) -> None:
        self.assertEqual(
            extract_candidate("'''return a;''' ```return b;```"),
            "return a;",
        )

    def test_non_string_response_rejected(self) -> None:
        with self.assertRaises(ResponseExtractionError):
            extract_candidate(None)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
