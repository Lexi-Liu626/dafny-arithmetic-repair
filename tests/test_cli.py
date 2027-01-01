from __future__ import annotations

import contextlib
import io
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.cli import _resolve_lines, build_parser, load_dotenv  # noqa: E402


class CliTests(unittest.TestCase):
    def test_dotenv_does_not_override_existing_environment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / ".env"
            env_file.write_text(
                "OPENAI_API_KEY=from-file\nQUOTED='value'\n",
                encoding="utf-8",
            )
            with mock.patch.dict(
                os.environ,
                {"OPENAI_API_KEY": "already-set"},
                clear=True,
            ):
                load_dotenv(env_file)
                self.assertEqual(os.environ["OPENAI_API_KEY"], "already-set")
                self.assertEqual(os.environ["QUOTED"], "value")

    def test_inline_and_file_line_values(self) -> None:
        source = Path("sample.dfy")
        self.assertEqual(_resolve_lines(source, "10; 12;10"), [10, 12])
        with tempfile.TemporaryDirectory() as tmp:
            lines_file = Path(tmp) / "lines.txt"
            lines_file.write_text("4; 7\n", encoding="utf-8")
            self.assertEqual(_resolve_lines(source, str(lines_file)), [4, 7])

    def test_cli_models_are_limited_to_paper_models(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            ["--source", "example.dfy", "--model", "mistral7b"]
        )
        self.assertEqual(args.model, "mistral7b")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                parser.parse_args(["--source", "example.dfy", "--model", "deepseek"])


if __name__ == "__main__":
    unittest.main()
