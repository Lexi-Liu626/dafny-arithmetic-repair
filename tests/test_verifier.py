from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.verifier import (  # noqa: E402
    DafnyCliVerifier,
    discover_dafny_exe,
)


class VerifierTests(unittest.TestCase):
    def test_command_and_environment_isolate_candidate_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "Dafny.exe"
            exe.write_text("stub", encoding="utf-8")
            candidate = root / "check.dfy"
            candidate.write_text("method m() {}", encoding="utf-8")
            captured: dict[str, object] = {}

            def fake_run(command, **kwargs):
                captured["command"] = command
                captured["kwargs"] = kwargs
                return subprocess.CompletedProcess(
                    command, 0, stdout="verified", stderr=""
                )

            verifier = DafnyCliVerifier(
                exe,
                verification_time_limit=20,
                process_timeout=30,
                base_env={"APR_WORKDIR": str(root)},
            )
            with mock.patch("dafny_repair.verifier.subprocess.run", fake_run):
                result = verifier.verify(candidate, root)

            self.assertTrue(result.ok)
            self.assertEqual(result.exit_code, 0)
            command = captured["command"]
            self.assertEqual(
                command,
                [
                    str(exe.resolve()),
                    "verify",
                    "--verification-time-limit",
                    "20",
                    str(candidate.resolve()),
                ],
            )
            kwargs = captured["kwargs"]
            self.assertEqual(kwargs["cwd"], root.resolve())
            self.assertEqual(kwargs["env"]["APR_REPAIR_OFF"], "1")
            self.assertEqual(kwargs["env"]["APR_FAULT_LOC_OFF"], "1")
            self.assertEqual(kwargs["env"]["DOTNET_ROLL_FORWARD"], "LatestMajor")

    def test_nonzero_exit_is_failed_candidate_not_exception(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "Dafny.exe"
            exe.write_text("stub", encoding="utf-8")
            candidate = root / "check.dfy"
            candidate.write_text("method m() {}", encoding="utf-8")
            completed = subprocess.CompletedProcess(
                ["Dafny.exe"], 4, stdout="", stderr="verification failed"
            )
            verifier = DafnyCliVerifier(exe)
            with mock.patch(
                "dafny_repair.verifier.subprocess.run",
                return_value=completed,
            ):
                result = verifier.verify(candidate, root)
            self.assertFalse(result.ok)
            self.assertEqual(result.exit_code, 4)

    def test_timeout_is_failed_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exe = root / "Dafny.exe"
            exe.write_text("stub", encoding="utf-8")
            candidate = root / "check.dfy"
            candidate.write_text("method m() {}", encoding="utf-8")
            verifier = DafnyCliVerifier(exe, process_timeout=0.01)
            with mock.patch(
                "dafny_repair.verifier.subprocess.run",
                side_effect=subprocess.TimeoutExpired(["Dafny.exe"], 0.01),
            ):
                result = verifier.verify(candidate, root)
            self.assertFalse(result.ok)
            self.assertTrue(result.timed_out)
            self.assertIsNone(result.exit_code)

    def test_explicit_discovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "Dafny.exe"
            exe.write_text("stub", encoding="utf-8")
            self.assertEqual(discover_dafny_exe(exe), exe.resolve())


if __name__ == "__main__":
    unittest.main()
