# Paper Reading Notes

## Bibliographic information

- Title: Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs
- Authors: Valentina Wu, Alexandra Mendes, Alexandre Abreu
- Venue: SEFM 2025, LNCS, pp. 261–278
- DOI: https://doi.org/10.1007/978-3-032-10444-1_16
- Preprint: https://arxiv.org/abs/2507.03659
- Author implementation: https://github.com/VeriFixer/APRepair-of-Arithmetic-Programs-in-Dafny-using-LLMs
- Paper PDF: https://archimendes.com/publication/2025/sefm_repair/SEFM_Repair.pdf

## Research problem and assumptions

The paper targets arithmetic faults in Dafny programs. Rather than relying only on finite test suites, it uses formal contracts such as `requires`, `ensures`, and loop invariants as the correctness oracle. The approach assumes that the specification is correct and that each input program contains a single bug; it is not a general-purpose repair method for arbitrary bug classes. (Sections 1 and 3–4; PDF pp. 1, 4–8.)

## Three-stage workflow

1. **Fault localization:** Hoare-logic-based static reasoning propagates logical state conditions through statements and checks whether the derived state entails the required postcondition.
2. **LLM patch generation:** For each suspicious line, the prompt includes method context and the specification, marks the candidate with `//buggy line`, and asks for the replacement line.
3. **Patch validation:** The candidate is inserted and checked by Dafny. The verifier, backed by Boogie and Z3, decides whether the patch satisfies the formal specification. (Sections 2, 4–5; PDF pp. 2–3, 7–11.)

## Hoare-logic localization

The method reasons with Hoare triples `{P} S {Q}`, where `P` is the precondition, `S` is a statement or statement sequence, and `Q` is the required postcondition. It is static reasoning, not symbolic execution. At key points such as returns and loop boundaries, the implementation generates entailment obligations. The antecedent (computed state) is represented as Dafny `requires`; the consequent (required property) becomes `ensures`. A failed lemma marks its associated statement or block as suspicious. The result may contain multiple lines rather than one exact faulty line. (Section 4.1 and Section 5.1; PDF pp. 7–9.)

## Patch generation and validation

The prompt contains method context, the formal specification, and a marked suspicious line. The paper evaluates GPT-4o mini, Llama 3, Mistral 7B, and **Llemma 7B**. For each suspicious line, the tool allows at most three model attempts. Candidate patches are inserted and re-verified; the LLM proposes, while Dafny determines validity. (Sections 4.2 and 5.2; PDF pp. 8–11.)

## Experimental setup

The benchmark is DafnyBench with arithmetic mutations. The paper reports 447 mutations in `hints_removed` and 2,657 in `ground_truth`. Mutation operators include operator replacement, coefficient modification, variable reordering, and combined mutations. Local models are run through LM Studio and GPT-4o mini through the OpenAI API. (Sections 5–6.1; PDF pp. 9–13.)

## Metrics and reported results

| Metric | Paper result |
|---|---|
| Fault localization, both datasets | 89.7% |
| `hints_removed` localization | 397/447 = 88.8% |
| `ground_truth` localization | 2387/2657 = 89.8% |
| GPT-4o mini repair success, `hints_removed` | 71.59% |
| GPT-4o mini repair success, `ground_truth` | 74.71% |
| Average attempts per successful repair | 1.14 |

The abstract/summary also reports 74.18% repair success for GPT-4o mini, while Table 2 gives dataset-specific values above. Keep the contexts separate rather than treating them as identical. (Section 6.2; PDF pp. 13–16.)

## Limitations and threats to validity

- The specification is assumed correct; an incorrect contract can mislead localization and validation.
- The target scope is arithmetic bugs and the method assumes a single bug per program.
- Repeated assignments can cause state substitution to associate a failed condition with a later statement.
- Loop termination/decreases obligations are not fully covered by partial-correctness reasoning.
- Some constructs and ghost-variable cases are not fully supported; verifier timeouts affect results.
- The paper reports a lexicographic lemma-name association issue for names such as `check_10` and `check_2`.
- LLM output may be malformed or irrelevant, and prompt wording affects outcomes.
- Mutations are artificially injected; models may have seen original correct programs during training. (Sections 6.2–7; PDF pp. 14–17.)

## Reproduction status

| Component | Paper method | Current project status |
|---|---|---|
| Dafny environment | Author-modified Dafny and Z3 | Member B environment and verification baseline documented |
| Fault localization | Hoare-state reasoning and generated lemmas | Reproduced on `hints_removed`; see `docs/fault-loc-results.md` |
| LLM patch generation | Prompted candidate line generation | Member A module and 65 offline tests completed; Mistral 7B smoke test and full 447-sample `hints_removed` run completed |
| Patch validation | Re-run Dafny, up to three attempts per suspicious line | Verified end-to-end on Mistral 7B: 195/447 repaired (43.62%), avg attempts 1.231 |
| Overall reproduction | Complete localization and repair pipeline | Verification/localization reproduced on 447 samples and Mistral repair completed; GPT-4o mini, Llama 3 and Llemma 7B full runs remain |

## Reference

Wu, V., Mendes, A., & Abreu, A. (2025). *Specification-Guided Repair of Arithmetic Errors in Dafny Programs using LLMs*. SEFM 2025, pp. 261–278. https://doi.org/10.1007/978-3-032-10444-1_16
