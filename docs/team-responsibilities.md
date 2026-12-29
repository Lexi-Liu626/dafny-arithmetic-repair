# Team Responsibilities

Two-person project. Both members should understand the full pipeline; ownership below reduces file conflicts.

## Member A — LLM and repair pipeline
- Extract the paper's fault-localization and LLM repair details together with Member B.
- Own LLM client abstraction, prompt construction, response parsing, and candidate generation.
- Own repair orchestration and retry handling once the paper's exact procedure is confirmed.
- Record model name/version, prompt, parameters, raw outputs, and API cost where available.

Suggested ownership:
- src/llm/
- src/repair/
- tests/test_llm_*.py
- docs/prompt-records.md

## Member B — Dafny, specifications, and evaluation
- Extract the paper's Dafny and Hoare-logic details together with Member A.
- Own Dafny installation, invocation wrapper, verifier output parsing, and example programs.
- Own benchmark preparation and evaluation scripts after the benchmark protocol is confirmed.
- Record Dafny version, command lines, verifier logs, and evaluation denominators.

Suggested ownership:
- src/dafny/
- src/localization/
- examples/
- tests/test_dafny_*.py
- experiments/

## Shared responsibilities
- Jointly review the full paper and agree on a paper-faithful specification.
- Agree on Python interfaces before implementation.
- Review each other's pull requests.
- Integrate and run end-to-end tests together.
- Write the final report and clearly label exact reproduction vs. adaptations.

## Collaboration rules
1. Each member works on a separate branch.
2. Avoid simultaneous edits to the same file.
3. Merge through pull requests into main.
4. Never commit API keys, access tokens, or private credentials.
5. Every experiment must be reproducible from a recorded configuration.
