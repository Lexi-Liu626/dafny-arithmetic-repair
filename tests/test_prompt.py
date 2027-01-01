from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.prompt import (  # noqa: E402
    PromptConstructionError,
    SYSTEM_PROMPT,
    build_user_prompt,
    mark_buggy_line,
    parse_suspicious_lines,
    replace_line,
)


class PromptTests(unittest.TestCase):
    def test_system_prompt_matches_listing_1_5(self) -> None:
        expected = (
            "You are a software expert specializing in formal methods using the "
            "Dafny programming language. You receive the following program where "
            "a verifier error message indicates an issue. The error is due to a "
            'buggy line, which is marked with the comment "//buggy line". Your '
            "task is to correct the buggy line to ensure the program verifies "
            "successfully.\n Do not include explanations.\n Return only fixed "
            "line.\n Here is the code: \n"
        )
        self.assertEqual(SYSTEM_PROMPT, expected)

    def test_mark_buggy_line_keeps_author_newline_behavior(self) -> None:
        source = "method m(x: int) returns (y: int)\n  y := x * 1;\n}\n"
        actual = mark_buggy_line(source, 2, newline="\n")
        self.assertEqual(
            actual,
            "method m(x: int) returns (y: int)\n"
            "  y := x * 1; //buggy line\n\n"
            "}",
        )

    def test_user_prompt_is_marked_source_plus_suffix(self) -> None:
        self.assertEqual(
            build_user_prompt("code //buggy line"),
            "code //buggy line\nfixed line: \n",
        )

    def test_replace_line_replaces_entire_line(self) -> None:
        source = "method m()\n    return 1;\n}"
        self.assertEqual(
            replace_line(source, 2, "return 2;", newline="\n"),
            "method m()\nreturn 2;\n}",
        )

    def test_invalid_line_number(self) -> None:
        with self.assertRaises(PromptConstructionError):
            mark_buggy_line("method m() {}", 2)
        with self.assertRaises(PromptConstructionError):
            replace_line("method m() {}", 0, "x")

    def test_parse_suspicious_lines(self) -> None:
        self.assertEqual(parse_suspicious_lines("10; 12;10;\n20"), [10, 12, 20])


if __name__ == "__main__":
    unittest.main()
