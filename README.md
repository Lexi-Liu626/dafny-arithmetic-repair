# Dafny Arithmetic Error Repair

A course reproduction project for the paper:

**Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs**

- Authors: Valentina Wu, Alexandra Mendes, Alexandre Abreu
- Preprint: https://arxiv.org/abs/2507.03659
- Project status: planning and environment setup

## Goal

Reproduce the paper's specification-guided workflow for localizing and repairing arithmetic bugs in Dafny programs, using formal specifications and an LLM-generated repair candidate, with the Dafny verifier deciding whether a candidate is acceptable.

## Current status

- [x] GitHub repository created
- [x] Initial project documentation scaffolded
- [ ] Read the full paper and extract implementation details
- [ ] Set up and record the Dafny toolchain
- [ ] Obtain and inspect the benchmark / source artifacts
- [ ] Implement fault localization
- [ ] Implement LLM repair generation
- [ ] Integrate verifier-in-the-loop validation
- [ ] Run experiments and compare results

## Repository layout

    docs/          paper notes, reproduction plan, team responsibilities
    src/           implementation
    examples/      small manually checked Dafny examples
    tests/         unit and integration tests
    experiments/   experiment scripts and configurations
    results/       generated results (do not commit secrets or private data)

## Reproduction principles

1. Separate facts explicitly stated in the paper from our implementation assumptions.
2. Do not claim exact reproduction unless the benchmark, model settings, and evaluation protocol have been checked against the paper.
3. Keep API keys and credentials out of Git.
4. Use branches and pull requests; do not have multiple agents edit the same files concurrently.
5. Record tool versions, model identifiers, prompts, random seeds (when applicable), and failures.

See docs/reproduction-plan.md and docs/team-responsibilities.md.
