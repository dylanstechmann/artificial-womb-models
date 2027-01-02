# UNSENT Specialist Review Brief 2 — Ex-Vivo Placental Transport & `13C` Metabolic Partitioning (`T06` Track 2)

**Status:** **UNSENT INTERNAL DRAFT** (`no_author_contact = true`; no author, institution, clinician, or reviewer has been contacted; sending requires a separate explicit owner instruction).
**Target reviewer role:** Placental physiology, ex-vivo cotyledon perfusion metrology, and stable-isotope (`13C`) metabolic flux analysis ([UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](../../UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md)).
**Authorship & epistemic boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All model fits, identifiability proofs, and forensic cell audits below are **agent-run**; [EVIDENCE.md](../../EVIDENCE.md) reflects a `2026-12-08` owner curation pass with independent external specialist review (`T05`/`T06`) still pending. Strictly non-clinical and non-protocol: `biological_gates_advanced: 0` (`G1`–`G8` unchanged), `clinical_setpoints: false`, `protocol_instruction: false`, `procurement_authorized: false`, `cross_species_pooling: false`.

---

## 1. Scientific Review Question

Our early-support architecture decision ([EARLY_SUPPORT_LINKAGE_DECISION_2026-10-11.md](../../EARLY_SUPPORT_LINKAGE_DECISION_2026-10-11.md)) hinges on separating **material delivery (`D`)**, **recipient metabolic use (`M`)**, and **developmental progression (`P`)** in the same source-defined units. Do our retrospective human ex-vivo placental transport partial-identifiability bounds (Benchmark 2A) and `13C` positional-isotopomer TCA identifiability theorems (Module 2B) accurately define the minimum measurement panels needed to prevent delivery-only and bulk-precursor false reassurance?

We ask for a claim-by-claim **accept / revise / insufficient** verdict only — not a perfusion protocol, assay recipe, or biological validation endorsement.

---

## 2. Quantified Software & Biophysics Contributions (100% Pure Python Stdlib)

Both benchmarks run clean-checkout with `dependencies = []`, deterministic SHA-256 receipts (`verify-bundle --strict`), exact-byte `rerun-bundle` replay, zero cross-lab parameter borrowing, and strict separation between tracked public datasets and opt-in local source files.

### A. Benchmark 2A — Ex-Vivo Human Placental Transport & Partial Identifiability (`placental-transport-benchmark`, `R-19`)
Physically segregates three distinct perfusion protocols so incompatible geometries and reservoirs are never pooled:
- **2A-i Open-Circuit Single-Pass Paired Wash-In (`Faure Bardon 2020`, `912` rows, `n = 5` LMV + `n = 3` MBV):** Preserves `16` blanks with `0.00e+00` `FC/MC` vs. cached `FTR` residual and zero closed-circuit `Vf/Vm` assumptions. `5/8` cotyledons hit the `0.25 min` antipyrine sampling floor; drug-specific tissue lag beats hydraulic-only `O0` by AICc in `5/5` LMV (LOPO-CV RMSE `0.0764 -> 0.0687`, median `tau_O1 = 22.18 min`) and `3/3` MBV (`0.0269 -> 0.0181`, median `tau_O1 = 14.09 min`).
- **2A-ii Closed-Circuit Concentration-Space `[1/min]` Identifiability (`M0/M1/M2` + Profile-Likelihood Ridges):** Exact `3×3` symmetric Jacobi eigendecomposition matching RK4 `< 1e-8` (`< 1e-12` conservation):
  - `Eliesen 2024` (`n = 3` + no-placenta control confirming `0.00000 /min` tubing loss): reversible tissue binding `M1` halves LOPO-CV RMSE (`4.36 -> 2.15 nM`) while `k_fm` varies `<= 1.15×` across `Vm/Vf in [0.5, 2.5]`.
  - `Mandelbrot 2019` (`n = 5`): exposes `0.27%–0.74%` flat `M2` profile-likelihood ridges on Placentas 1–3 where `k_mf` trades off **`2.29×–2.43×`** against `k_loss` while `k_fm` remains tightly identified — proving dimensional permeability `PS` is unidentifiable without per-cotyledon volume logs and tissue recovery.
  - Opt-in local `Mathiesen 2020` (`n = 22`, `2,700` within OK duration, `1,008` fitted paired Cortisol/Tryptophan cells): `M2` beats passive `M0` by BIC in **`21/21`** cortisol runs (median RMSE `113.7 -> 8.5 nM`), and `11β-HSD2` inhibition (`carbenoxolone`) cuts median `k_loss` by **`40.8%`** while raising intact `k_fm` **`1.98×`** (vs. `1/21` on passive comparator tryptophan).
- **2A-iii Exact 4-Part Mass Balance (`Ashley 2022`, `n = 5`, `13C-25(OH)D3`):** `maternal_loss = fetal_transfer + metabolized + tissue_retained` closes to **`0.00e+00 pmol/min/g`** across all `5` placentas. Mean fate is `12.3%` fetal / `72.8%` metabolized / `14.9%` tissue-retained — proving naive maternal-loss inference overestimates true fetal delivery by **`3.88×–32.51×`** (mean `14.44×`, flux-weighted `10.12×`).
- **6-Study Forensic Comparability Context (`R-03`):** Cell-level audits of `Mathiesen 2020`, `Eliesen 2024`, `Schoenmakers 2025` (Table 1 BMI arithmetic contradictions; `0/4` eoPE perfused), `Bryant 2025` (`31->28->8–10` cascade; `-15%` to `-16%` 4 h Control decay; `30–36%` tissue sequestration), `Ollivier 2026` (Results-vs-Table-S1 antipyrine FTR/ratio swap; `18.29 pp` group-volume error), and `Loza 2026` (`7->5+2` disposition; asymmetric maternal sampling) confirm all six remain ineligible for full dimensional `PS` calibration without paired volume and recovery accounting.

### B. Module 2B — `13C` Carbon Partitioning & Flux-Identifiability Benchmark (`carbon-partitioning-benchmark`, `R-22`)
- **Solvers & exact theorems (`T1`–`T5`, clean-checkout verified):** Exact 16-state steady-state positional isotopomer TCA solver with exact 10-orbit palindromic reduction (`2.22e-16` parity), `G6P`/`PPP` shuffling, and exact divided-difference 3-compartment kinetic ODE (`< 3e-15` vs. RK4, explicitly disclosing destructive serial litter sampling):
  - **`T1` (Flux-scale invariance, `0.0` diff):** Steady-state MIDs identify flux ratios only, never absolute turnover rates.
  - **`T2` (Kinetic turnover-vs-pool confounding, `0.0` diff):** Scaling `(v, C) -> (lambda*v, lambda*C)` preserves `k = v/C` identically.
  - **`T3` (Pre- vs. post-AKGDH confounding without Glutamate):** Holding `(1 - phi_gln)(1 - phi_post_akg) = 0.63` gives exact **`0.0`** difference across `Cit`, `Suc`, and `Mal` MIDs, while **Glutamate** separates by `0.0831` — proving Glutamate MIDs are mathematically mandatory to resolve glutamine entry vs. post-AKGDH dilution.
  - **`T4` (Spectral conditioning & profile bounds):** `Cit+Glu+Suc+Mal` achieves full **rank `5`** (`cond(J^T J) = 47.93`), whereas dropping Glutamate drops rank to **`4`** (`Cit+Suc+Mal`) and measuring `Cit+Mal` alone collapses rank to **`3`**.
  - **`T5` (Synthetic recovery & nuisance bands):** Noiseless recovery to `2.05e-12`, paired with MS1 positional-skew (`9` corners) and Pyruvate-vs-Lactate precursor sensitivity bands.
- **Opt-in `Solmonson 2022` OOXML verification (`MOESM5` + `MOESM10`):** Bounded, fail-closed pure-stdlib OOXML reader (`0` raw formulas, `1,558` derived formulas audited read-only with `formulas_executed: false`) across all **`139`** placentas (`E9.5`/`E10.5` × `WT`/`HET`/`MUT`), proving `E10.5 MUT` `Cit2/Pyr3` exhibits an upward inversion (`0.699 -> 0.919` RoM) caused by bulk pyruvate dilution, whereas precursor-invariant downstream ratios **`Suc2/Cit2` (`0.803 -> 0.657`)** and **`Mal2/Cit2` (`0.696 -> 0.523`)** expose the true LIPT1 TCA block (`D` vs. `M` separation).

---

## 3. Interactive Verification — Live Explorer Deep-Links

Open locally (`python3 -m http.server --directory docs/explorer 8080`) or via GitHub Pages once merged to `main` (`https://dylanstechmann.github.io/artificial-womb-models/`):

- **Live 16-State `13C` TCA & Rank-5 vs. Rank-3 Proof:** [Studio 3 — 13C TCA Lab](../explorer/index.html#studio=metabolism&preset=tca) (`#studio=metabolism&preset=tca`)
- **Ex-Vivo Human Placental Transport Benchmarks (`Faure Bardon`, `Eliesen`, `Mandelbrot`, `Ashley`):** [Studio 3 — Placental Transport](../explorer/index.html#studio=metabolism&preset=placenta) (`#studio=metabolism&preset=placenta`)
- **Human Transition Continuity & Protected Claims:** [Studio 1 — Transitions](../explorer/index.html#studio=evidence&preset=transitions) (`#studio=evidence&preset=transitions`)

---

## 4. Requested Specialist Decisions (`accept / revise / insufficient`)

1. **Perfusion minimum data contract (`R-03`, `R-19`):** Do the `Mandelbrot 2019` `(Vm/Vf, k_loss)` ridge (`2.29×–2.43×`) and `Ashley 2022` `3.88×–32.51×` naive maternal-loss bias justify making per-cotyledon volume logs, matched maternal/fetal sampling times, viability-decay controls, and terminal tissue-recovery assays mandatory in `T04` perfusion intake?
2. **`13C` metabolic-use (`M`) panel requirement (`R-01`, `R-22`):** Should future `G2` `13C` tracing readouts require **Glutamate MIDs** (to break `T3` pre-/post-AKGDH confounding and achieve rank-5 conditioning) plus precursor-invariant downstream ratios (`Suc2/Cit2`, `Mal2/Cit2`) rather than relying on `Cit2/Pyr3` alone?
3. **Destructive-sampling boundary (`T04` / `R-22`):** Given that `Solmonson 2022` serial litter kinetics are destructive, what non-destructive or paired readout bridge (e.g., spent-medium isotopologues paired with terminal morphology) best satisfies same-unit `D/M/P` linkage in `G2`?

**Primary source & software credits:** Faure Bardon et al. (2020), Eliesen et al. (2024), Mandelbrot et al. (2019), Mathiesen et al. (2020), Ashley et al. (2022), Ollivier et al. (2026), Loza et al. (2026), Schoenmakers et al. (2025), Bryant et al. (2025), Solmonson et al. (2022, *Nature*); 100% pure Python stdlib implementation.
