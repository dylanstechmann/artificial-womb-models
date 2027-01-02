# Owner Decision Ballot — 2027-01-09 Ninety-Day Program Audit

**Prepared:** 2027-01-02 (7 days ahead of the `2027-01-09` ninety-day audit target in [PROGRAM_PLAN.md](../../PROGRAM_PLAN.md))
**Authoring class:** AI-assisted preparation for a personal hobby and learning project (**agent-run**, not owner-signed and **not** independent external specialist review).
**Standing guardrails:** `no_author_contact = true` (zero external outreach), `biological_gates_advanced: 0` (`G1`–`G8` unchanged), `clinical_setpoints: false`, `procurement_authorized: false`, `all_prices_null: true`, `protocol_instruction: false`, `cross_species_pooling: false`. No readiness percentage or completion guarantee is asserted.

---

## 1. Software, Benchmark & External Compute Sign-Off (`R-17`–`R-28` + Wave I)

Full technical pre-audit triage for `R-17`–`R-27` lives in [AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md](../../AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md). Mark each item below as **Accept (software/benchmark baseline only — `0` gates moved)**, **Revise**, or **Hold**:

| ID | Wave / Scope | Key Verified Basis (`0` biological/clinical gates moved) | Owner Disposition |
| --- | --- | --- | --- |
| **R-17** | Wave 15A/B (`dimensional-measurement-ledger` `T36–T39` + 22-ext governance) | Merged on `main` (`58ac292`); `16` normalized channels (`price: null`), dual-role `arterial_pressure_mmHg`. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-18** | Wave 15C (`Blauvelt/Roy 2025`, `Yu 2026`, `Schubert 2026` forensic audits) | Merged on `main` (`58ac292`); see Section 2 split curation vote below. | `[ ] Split (Sec. 2)` `[ ] Hold all` |
| **R-19** | Wave A+B1 (`54`-source `config/evidence.json`, Atlas & Benchmark 2A placenta) | Merged on `main` (`58ac292`); Wave D added 4-check gate & clean-checkout exact replay. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-20** | Wave B2 (Module 1B niche mechanics `40 s` vs `1,000 s` + poroelastic scaling) | Merged on `main` (`58ac292`); Wave D added `--root` & exact replay. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-21** | Wave C Module 2A (`avascular-diffusion-benchmark`, 1D coupled 4-species FVM) | PR #15 (`8aa64d5`, `9/9` remote CI green); `<= 5.29e-15` carbon conservation; species-separated. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-22** | Wave C Module 2B (`carbon-partitioning-benchmark`, 16-state `13C` TCA + OOXML) | PR #15 (`8aa64d5`, `9/9` remote CI green); `T1`–`T5` proofs; opt-in `Solmonson 2022` `139` placentas. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-23** | Wave D Track D3 parity + Module 3A (`ap-oxygenator-benchmark`, `d^-4` wall) | Tag `checkpoint/wave-d-review-fixes-r7-2026-12-29` (`3f4cb4d`); `6/6` gates, `45` rerun kinds. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-24** | Wave D Module 3B (`causal-state-estimation-benchmark`, EKF/UKF + FIM/CRLB) | Tag `checkpoint/wave-d-review-fixes-r7-2026-12-29` (`3f4cb4d`); `2->4` FIM rank, `6/6` cross-sectional rejects. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-25** | Wave E Module 3C (`closed-loop-ap-control-benchmark`, hemolysis + failover) | Tag `checkpoint/wave-e-d29-closed-loop-control-and-failover-2026-12-29` (`14f2ef1`); `6/6` gates, `46` rerun kinds. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-26** | Wave F Colab Study 3.4 (`100k` Pareto + `100k` control) & Study 3.2 (`60k` NUTS) | Tag `checkpoint/wave-f-...` (`c2537eb`, `2.22 CU`); `13/13` stdlib parity tests, `6` counterexamples. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-27** | Wave G Colab Study 3.1 (`1,105` 3D coupled reaction-diffusion & Krogh solves) | Tag `checkpoint/wave-g-...` (`84e6188`, `0.55 CU` run); `13/13` stdlib parity tests, `3.31e-15` carbon residual. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **R-28** | Wave H Live Explorer (`docs/explorer/`, 6 studios, float64 Python↔JS parity) | PR #16 (`3139872`, `7/7` CI green, `deploy` skipped off-`main`); zero-CDN; needs Wave H doc sync. | `[ ] Accept` `[ ] Revise` `[ ] Hold` |
| **Wave I (`R-29`)** | End-goal acceleration wave (Track A1 Explorer UX + CSV overlay; Track A2 this pre-audit package & 4 `T06` briefs; Track B1 non-biological MCL benchtop bridge & phantom spec; Track B2 OED experiment matrix & machine-checkable RTM; Track C Module 2C early vascular-onset benchmark; Track D external Colab Study 3.3 3D cannula/header CFD [COLAB_3D_CANNULA_CFD_VALIDATION_2027-01-02.md](../COLAB_3D_CANNULA_CFD_VALIDATION_2027-01-02.md)) | Branch `agy/wave-i-end-goal-acceleration-2027-01-02`: `103/103` CLI parity, `11/11` D29 benchmarks (`50` rerun kinds), Study 3.3 completed on Tesla T4 (`35` 3D open + `7` periodic solves, `1.48 CU`, `11/11` parity tests `0` skips, `18/18` witnesses `< 1e-9`). | `[ ] Accept` `[ ] Revise` `[ ] Hold` |

---

## 2. `EVIDENCE.md` Curation Decisions (`R-18` & `2027-01-02` Dataset Re-Check)

Preserving [OWNER_REVIEW_LOG_2026-12-08.md](../../OWNER_REVIEW_LOG_2026-12-08.md) (`54` rows, `0` edits made here; independent external review `T05`/`T06` remains pending):

- **Blauvelt, Roy et al. (2025, `PMC12478335` + `DATA S1` DOCX):** `[ ] Promote to EVIDENCE.md` (advisory: upgrades `2026-12-08` metadata-only hold after full 97-cell DOCX audit) / `[ ] Keep held`
- **Yu et al. (2026, `PMC13752276`, `CC BY-NC-ND 4.0`):** `[ ] Promote to EVIDENCE.md` (advisory: strictly `Mus musculus` `G1/G2` universal Day-5 resorption; zero raw redistribution) / `[ ] Keep held`
- **Schubert et al. (2026, `PMC13672049`):** `[ ] Hold out of EVIDENCE.md` (advisory: single-run `n = 1` adult porcine-blood benchtop hardware, matching `Heyer 2024`/`2025` holds) / `[ ] Promote`
- **Unreviewed preprints & suppressed `GSE263528` (`PRJNA1097989`):** Live `2027-01-02` metadata re-check ([DATASET_STATUS_RECHECK_2027-01-02.md](DATASET_STATUS_RECHECK_2027-01-02.md)) confirms **zero status change** (`GSE263528` SRA runs still not public; `Bi 2026` paywalled; `Lokshtanov 2026`, `Gurhan 2026`, and `Tan/Yao/Sun 2026` all remain bioRxiv v1 with no journal publication).
  - `[ ] Confirm all three preprints remain Held out of EVIDENCE.md and GSE263528 stays at enriched/suppressed status`

---

## 3. Independent Specialist Review (`T05`/`T06` — Held 83 Days Since `2026-10-11`)

Four concise ~2-page **UNSENT** role-split specialist briefs (replacing the 135 KB monolithic [UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](../../UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md) for practical external review) are ready for inspection:

1. [T06 Brief 1 — Embryology, Niche Mechanics & 1D/3D Diffusion](T06_BRIEF_1_EMBRYOLOGY_DIFFUSION.md) ([Explorer Studio 2](../explorer/index.html#studio=diffusion&preset=waveg))
2. [T06 Brief 2 — Ex-Vivo Placental Transport & 13C Metabolic Partitioning](T06_BRIEF_2_PLACENTA_METABOLISM.md) ([Explorer Studio 3](../explorer/index.html#studio=metabolism&preset=tca))
3. [T06 Brief 3 — AP Oxygenator Hydraulics, Hemolysis & 100k Pareto Cliff](T06_BRIEF_3_AP_OXYGENATOR_HYDRAULICS.md) ([Explorer Studio 4](../explorer/index.html#studio=oxygenator))
4. [T06 Brief 4 — Ovine Observability, Closed-Loop Control & Nonliving Bench](T06_BRIEF_4_CONTROLS_OBSERVABILITY_BENCH.md) ([Explorer Studio 5](../explorer/index.html#studio=ovine&preset=ridge))

**Owner choice (standing instruction remains `no_author_contact = true` until explicitly changed):**
- `[ ] Option A — Keep T05 held & briefs UNSENT`: continue strictly as a personal hobby/learning offline software & evidence-mapping repository (honestly acknowledging biological/clinical gates `G1`–`G8` cannot advance without external evidence per [PROGRAM_PLAN.md](../../PROGRAM_PLAN.md)).
- `[ ] Option B — Authorize targeted independent review (separate explicit owner instruction required)`: select which brief(s) `[ ] 1` `[ ] 2` `[ ] 3` `[ ] 4` to send through an owner-chosen independent specialist channel (never automated by agents).

---

## 4. Owner Resource, Jurisdiction & Benchtop Metrology Constraints (`U06`/`U09`/`U13`)

Reference: [PROGRAM_STATUS.md](../../PROGRAM_STATUS.md), [OWNED_PLATFORM_OPTIONS_2026-10-11.md](../../OWNED_PLATFORM_OPTIONS_2026-10-11.md).

- **Jurisdiction / accountable institution (`U06`):** `[ ] Remain undecided / non-operational hobby scope` | `[ ] Specify jurisdiction:` `____________`
- **Pricing & procurement guardrail (`U09`):** `[ ] Keep all_prices_null: true & procurement_authorized: false past 2027-01-09` | `[ ] Authorize bounded nonliving metrology quote scoping`
- **Computer↔physical feedback (`U13` / `M22 -> M23`):** `[ ] Offline software & synthetic benchmarks only` | `[ ] Scope a zero-biology water/glycerol mock-circulation loop (MCL) metrology test rig` (no biological/animal/clinical work)

---

## 5. Branch Consolidation & Live GitHub Pages Landing Checklist (`Waves C–I -> main`)

`origin/main` remains at Wave A+B (`58ac292`); PR #15 (Wave C -> `main`, `9/9` CI green) and PR #16 (Wave H -> Wave G, `7/7` CI green, Pages `deploy` skipped off-`main`) leave Waves C–H unpublished publicly.

- `[ ]` **Step 1:** Finish Wave I verification (`fast_tests.py`, `clean_checkout_tests.py`, `build_explorer_data.py --check`, `verify_explorer_parity.mjs`, `audit-inventory` v5, `secrets-guard --staged`).
- `[ ]` **Step 2:** Consolidate Waves C–I cleanly onto `main` (close or retarget stacked PR #15 / PR #16 so one verified PR lands cleanly on `main` without losing Wave checkpoint tags).
- `[ ]` **Step 3:** Confirm GitHub Actions `Tests` (Python `3.10`/`3.12`/`3.13`) and `Deploy Live Explorer (GitHub Pages)` (`pages.yml`) complete green on `main`, publishing `https://dylanstechmann.github.io/artificial-womb-models/` ([local preview](../explorer/index.html#studio=evidence&preset=atlas)).
- `[ ]` **Step 4:** Record signed owner decisions from Sections 1–4 in a dated `OWNER_REVIEW_LOG_2027-01-09.md`, regenerate `PROGRAM_STATUS.md` if `roadmap.json` `assessment_date` is updated by owner approval, and create annotated tag `checkpoint/pre-audit-2027-01-09`.

**Owner signature / date (human-only):** `__________________________` / `2027-01-__`
