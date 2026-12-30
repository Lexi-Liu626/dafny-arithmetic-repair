from __future__ import annotations

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dafny_repair.config import (  # noqa: E402
    ModelConfigurationError,
    PAPER_MODELS,
    REQUEST_SETTINGS,
    get_model_profile,
)


class PaperModelCatalogTests(unittest.TestCase):
    def test_catalog_contains_only_paper_models(self) -> None:
        self.assertEqual(
            [profile.key for profile in PAPER_MODELS],
            ["gpt-4o-mini", "llama3", "mistral7b", "llemma7b"],
        )
        self.assertEqual(REQUEST_SETTINGS.temperature, 0.7)
        self.assertEqual(REQUEST_SETTINGS.max_tokens, 30)

    def test_original_model_identifiers(self) -> None:
        self.assertEqual(
            get_model_profile("gpt-4o-mini").model_id,
            "gpt-4o-mini-2024-07-18",
        )
        self.assertEqual(
            get_model_profile("llama3").model_id,
            "LM Studio Community/Meta-Llama-3-8B-Instruct-GGUF",
        )
        self.assertEqual(
            get_model_profile("mistral7b").model_id,
            "TheBloke/Mistral-7B-Instruct-v0.2-GGUF",
        )
        self.assertEqual(
            get_model_profile("llemma7b").model_id,
            "TheBloke/llemma_7b-GGUF",
        )

    def test_deepseek_is_not_part_of_current_baseline(self) -> None:
        with self.assertRaises(ModelConfigurationError):
            get_model_profile("deepseek")


if __name__ == "__main__":
    unittest.main()
