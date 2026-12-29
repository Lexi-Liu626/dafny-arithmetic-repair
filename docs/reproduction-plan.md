# Reproduction Plan

## 1. Paper identification

- Title: Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs
- Authors: Valentina Wu, Alexandra Mendes, Alexandre Abreu
- Preprint: https://arxiv.org/abs/2507.03659
- Publication information: SEFM 2025 (confirm against the final paper version)

## 2. Problem and high-level method

The paper studies automated repair of arithmetic faults in Dafny programs. Formal specifications (such as preconditions, postconditions, and loop invariants) are used as correctness information. At a high level, the approach:

1. Takes a Dafny program with a specification that is assumed to be correct.
2. Uses Hoare-logic reasoning and verifier-checked obligations to identify suspicious statements.
3. Prompts an LLM to synthesize a candidate replacement for a suspicious line.
4. Inserts the candidate and runs Dafny verification.
5. Accepts a candidate only when the verifier confirms the required specification.

The paper reports evaluation on DafnyBench. Exact reproduction requires checking the final paper and any released artifact for the precise dataset construction, filtering, mutation operators, prompts, model versions, retry policy, and metric denominators.

## 3. Scope and assumptions to verify

Before implementation, confirm from the full paper:

- Whether each input is assumed to contain exactly one bug.
- The precise supported Dafny constructs and arithmetic fault classes.
- How program states / Hoare triples are propagated.
- How verification lemmas are generated.
- How suspicious statements are selected and ordered.
- Exact LLM prompt templates and output constraints.
- Candidate retry and stopping rules.
- DafnyBench version, filtering, mutations, and evaluation splits.
- Exact definitions of localization and repair success.

Do not silently fill gaps with guesses. Record uncertain details in paper-notes.md.

## 4. Staged implementation

### Stage 0 — Paper and artifact audit
- Read the final paper, not only the abstract.
- Locate any author-released code, data, and supplementary material.
- Record tool versions and reproduce the documented environment where possible.
- Decide which results can be reproduced with available compute and model access.

### Stage 1 — Dafny baseline
- Install Dafny and its required runtime.
- Create a minimal valid Dafny program and verify it.
- Create a deliberately faulty arithmetic example and confirm the verifier rejects it.
- Record exact commands and version output.

### Stage 2 — Small end-to-end prototype
- Use a tiny, manually inspected example.
- Represent a buggy program, its specification, and the expected faulty statement.
- Implement a first localization path based on the paper's verified obligations.
- Ask an LLM for a replacement line.
- Run Dafny verification on the patched candidate.
- Keep this prototype separate from benchmark claims.

### Stage 3 — Paper-faithful implementation
- Implement the paper's localization and repair procedures after extracting exact details.
- Add tests for each supported construct and failure mode.
- Preserve raw model outputs and verifier logs for auditability.

### Stage 4 — Evaluation
- Recreate the benchmark preparation and mutations as described in the paper.
- Implement metrics using the paper's exact denominators and definitions.
- Compare results only where model, data, and settings are sufficiently aligned.
- Report deviations and resource limitations transparently.

## 5. Initial evaluation measures to extract

These are candidates to verify against the paper, not yet the final metric specification:

- Fault-localization coverage / success.
- Repair success rate under Dafny verification.
- Repair accuracy (whether the original faulty location was changed correctly), if defined by the paper.
- Number of LLM attempts per successful repair.
- Runtime and token/API cost as additional project measurements.

## 6. Risks

- Benchmark or artifact may be unavailable or have licensing restrictions.
- Current hosted models may differ from the models evaluated in the paper.
- Dafny version changes may affect verification behavior.
- A verifier-accepted patch only establishes correctness relative to the supplied specification; it does not prove the specification expresses intended behavior.
- API limits and model nondeterminism may affect results.

## 7. Immediate next actions

1. Obtain and read the final PDF and any released artifact.
2. Complete paper-notes.md with page/section references.
3. Set up Dafny and record the version.
4. Agree on module interfaces before parallel implementation.


## 8. Public reference implementation discovered

The authors' publication page links to a public implementation repository:

- https://github.com/VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs

Its README describes a C# / Dafny-based tool, a DafnyBench data-preparation workflow, shell scripts, and Jupyter notebooks. It documents dependencies including Dafny, Z3, Python, and (for its described workflow) Rider / LM Studio. Treat this repository as the primary implementation reference to inspect before writing a new implementation.

Important next audit:
- Check the repository license before copying or adapting code.
- Inspect its source structure and identify the actual entry point.
- Compare the checked-out code with the paper's final method and reported experiments.
- Confirm which dependencies and paths are outdated or Windows-specific.
- Do not assume the README's model names or commands exactly match the final paper without checking source and paper versions.

A reproduction may be more faithful and efficient by first building and running the authors' artifact, then making clearly documented adaptations (for example, changing the model endpoint) rather than reimplementing everything from scratch.
