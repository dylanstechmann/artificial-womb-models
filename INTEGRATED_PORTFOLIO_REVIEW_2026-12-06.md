# Integrated portfolio and resource review (T09) — Month-2 held review

Date: 6 December 2026, executed ahead of the 10 December 2026 second-month cadence target (56 days from the 11 October 2026 program origin; 34 days ahead of the 9 January 2027 ninety-day audit).
Roadmap tasks: T09 (review), with T05 and T06 as the registered dependency chain; decision **D24**.
Scope: second-month integrated portfolio and resource review; planning only; no author or institution contact; [EVIDENCE.md](EVIDENCE.md) unchanged.

**This remains a held review.** T09's registered dependency T05 (independent source and claim challenge) has been held since 11 October 2026 awaiting a genuinely independent reviewer, with no author contact permitted, so T06 remains an unsent draft and T09 cannot be marked complete. Per the plan's rule, this monthly critical-path review is executed on schedule to expose the standing dependency, record newly completed computational/evidence-audit work, and prepare the 9 January 2027 ninety-day audit without falsely completing T09 or advancing any biological or clinical gate.

## Accepted inputs present (as of 2026-12-06)

Complete with pinned evidence (planning, software, evidence-curation and modeling domains):
- Tasks **T01–T04, T07, T08, T12–T14, T16–T35** (29 completed tasks; **T32–T35** completed since the 13 November 2026 Month-1 held review).
- Milestones **M01, M03, M22**.

Held, waiting, or deferred (unchanged):
- **T05** `held` (56 days since 11 October 2026; awaiting independent reviewer);
- **T06** and **T09** `waiting_dependency`;
- **T10** and **T11** `held` per their stop rules;
- **T15** `deferred` to the private track (`ai-robot-parenting`).

## Progress since Month-1 review (2026-11-13 → 2026-12-06)

### 1. In silico competing-failure register completion (T32–T35 + tooling parity)

All four core competing failure modes enumerated in T18 ([WHOLE_INTERVAL_INSILICO_DESIGN_2026-10-17.md](WHOLE_INTERVAL_INSILICO_DESIGN_2026-10-17.md)) now have runnable, deterministically tested, dimensionless counterexample modules and non-mutating unpriced operational measurement addenda alongside T24/T25:

- **T32 (2026-11-15, D20):** Delay-matched shared-station observability (`station-observability-model`, [STATION_OBSERVABILITY_QUALIFICATION_2026-11-15.md](STATION_OBSERVABILITY_QUALIFICATION_2026-11-15.md)) — proves unit-local channels and lumped busy/outage flags cannot separate queueing from station outage; requires independent station operational state and active-unit occupancy.
- **T33 (2026-12-06, D21):** Stage-gated developmental-cue and tissue-use divergence (`cue-divergence-model`, [CUE_DIVERGENCE_QUALIFICATION_2026-12-06.md](CUE_DIVERGENCE_QUALIFICATION_2026-12-06.md)) — closes **Competing Failure #2 (tissue-use failure)** and temporal aspects of **Competing Failure #4 (missing cues/interactions)**; proves T21/T23/T24 and conserved cumulative cue dosing separate 0/3 pairs while paired `(cue_level, lineage_maturation)` separates 3/3.
- **T34 (2026-12-06, D22):** Anisotropic mechanical boundary-cueing and axis-polarity (`mechanical-cue-model`, [MECHANICAL_CUE_QUALIFICATION_2026-12-06.md](MECHANICAL_CUE_QUALIFICATION_2026-12-06.md)) — closes directional mechanical cueing under **Competing Failure #4**; proves isotropic wall strain (0/6), unoriented anisotropy (3/6), unsigned polarity (4/6), signed anisotropy alone (5/6), and signed polarity alone (5/6) all fail while paired `(signed_strain_anisotropy, signed_axis_polarity)` separates 6/6.
- **T35 (2026-12-06, D23):** Vascular shunt-redistribution and edema-masking (`shunt-redistribution-model`, [SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md](SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md)) — closes **Competing Failure #3 (vascular/fluid dysfunction: circulatory shunting and edema)**; proves T21/T23/T24 and conserved aggregate receipt/apparent mass separate 0/3 pairs, primary-organ-only maturation exhibits brain-sparing false reassurance, single channels separate only 2/3 pairs, and paired branch-resolved `(primary_maturation, visceral_maturation)` plus `edema_fraction` separates 3/3.
- **Offline viewer & rerun parity (2026-12-06):** `visualize-twin` now renders multi-world T33/T34/T35 bundles offline with kind-specific 3D axes and a 12-color palette, and `rerun-bundle` reproduces T32–T35 bundles byte-for-byte in scrubbed isolated subprocesses while keeping all existing M5 acceptance contracts intact.

### 2. Late-2026 primary-source screens and JATS audits (candidate, human review pending)

- [RECENT_LITERATURE_SCREEN_2026-12-06.md](RECENT_LITERATURE_SCREEN_2026-12-06.md) & [config/source_inventories/recent_literature_screen_2026_12_06.json](config/source_inventories/recent_literature_screen_2026_12_06.json): 21 newly verified DOIs (41/41 identifiers clean in `refcheck.py --scan`) plus live ClinicalTrials.gov v2 re-screen confirming **zero registered artificial-placenta / artificial-womb human clinical trials**.
- [KOSAKA_2025_HEPARIN_FREE_EXTEND_AUDIT_2026-12-06.md](KOSAKA_2025_HEPARIN_FREE_EXTEND_AUDIT_2026-12-06.md) (`audit-kosaka-source`): 107-cell SHA-256-pinned audit of CHOP EXTEND heparin-free ovine study (`PMC13608272`, `CC BY-NC-ND 4.0` XML retained locally only), exposing 15/27 (55.6%) pre-14-day exclusions, `n=4` vs `n=6` CT clot-burden denominators, pre-heparinized circuit + `0.25 IU/h` port heparin, and Table 3 thrombocytopenia/hypofibrinogenemia.
- [LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md](LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md): verbatim linkage resolution of `GSE263528` (`PRJNA1097989`) to Bi et al. (*Nat Cell Biol*, 2026-10-27; live SRA still suppressed) plus quantitative attrition screen of the two Nov 2026 continuous mouse *ex utero* preprints (Gurhan et al. PRI-ExUt sub-1% cumulative E9.5 yield, 0% past E9.5, 57.1% aberrant EPC visceral-endoderm wrapping, E8.5 neural-tube buckling; Tan et al. retained developmental delays).
- [MINNS_2026_FETAL_SHEEP_SHUNT_AUDIT_2026-12-06.md](MINNS_2026_FETAL_SHEEP_SHUNT_AUDIT_2026-12-06.md) (`audit-minns-source`): 28-cell SHA-256-pinned Table 1 audit of Minns et al. (2026, `PMC13669406`, `CC BY 4.0` XML retained locally only) plus DataCite metadata-only screen of Crowson et al.'s (2026) open Zenodo placental CFD solver/mesh DOIs (zero large mesh downloads, respecting the held branch).

None of these candidate records has been promoted into [EVIDENCE.md](EVIDENCE.md), and no biological or clinical gate (`G1`–`G8`) has moved.

## Comparison against G1, G2, G3 and the two-to-three-year horizon

- **G1 (architecture and observation decision):** Remains `not_selected`. The in silico discriminator suite (T17–T35) is now comprehensive across fluidic, mechanical, fault, contention, station-observability, cue-timing, directional-mechanics, and shunt/edema failure classes, but dimensionless discriminators never select a biological architecture without same-unit observations.
- **G2 (early progression with functional support):** Remains `not_established`. Late-2026 continuous mouse *ex utero* preprints (Gurhan et al.; Tan et al.) confirm sub-1% cumulative yield to E9.5 with a hard E9.5 chorioallantoic/placental wall and aberrant extraembryonic wrapping; human post-implantation assembloid models (Bi et al. 2026) remain short-window with suppressed raw SRA data.
- **G3 (sustained development and compatible changes):** Remains `not_established`. CHOP EXTEND heparin-free ovine runs (Kosaka et al. 2025) still show 55.6% pre-14-day exclusion, progressive thrombocytopenia/hypofibrinogenemia, and endpoint euthanasia without neonatal transition; Minns et al. (2026) empirically underscores arterial-oxygenation vs cerebral-delivery divergence under vasoactive stress.
- **Horizon & binding constraints (56 days elapsed since 2026-10-11):** Software, numerical verification, and primary-source curation are well ahead of schedule, while the **four non-computational bottlenecks remain completely unchanged**:
  1. independent scientific review capacity (**T05**, 56 days held — owner resource decision);
  2. qualified physical measurement / laboratory feedback capability (**U13**);
  3. jurisdiction, budget, and facility boundary (**U06**);
  4. ownership route and pricing (**U09**, all prices remain `null`).
  Compute is not the bottleneck (**T07**).

## Decision (D24)

**CONTINUE WITH DISCIPLINED STOP-FILTER** — With all four T18 competing failure classes now covered in silico (T19–T35) and major late-2025/2026 primary sources audited as review-ready candidates, **do not add further unmotivated dimensionless toy modules**. Future software or evidence work before the 9 January 2027 ninety-day audit should be limited strictly to: (a) a newly published primary source carrying raw quantitative tables that materially alters U01–U05, (b) an owner-approved `EVIDENCE.md` promotion or T05/T06 review action, or (c) concrete defects discovered during audit/testing. Keep T05/T06, T10/T11, and T09 honestly held/waiting; keep all biological/clinical gates unchanged.

## Readiness checklist for the 2027-01-09 ninety-day audit

1. **Human review of drafted candidate ledger rows (`EVIDENCE.md`):** Decide accept/revise/defer for Kosaka et al. (2025, `PMC13608272`), Minns et al. (2026, `PMC13669406`), `GSE263528` → Bi et al. (2026) linkage update, and Gurhan/Tan (Nov 2026) continuous mouse preprints.
2. **Independent scientific review decision (T05 / T06):** Confirm whether to commission an independent reviewer against the T04 contract + candidate evidence packets, or explicitly record continuing software/evidence-mapping-only operation without external engagement.
3. **Measurement-capability scoping choice (T24/T25 + T32–T35 addenda):** Review the unified unpriced measurement channel ledger — T24/T25 core 3 channels (`wall_strain`, `deep_receipt_rate`, `progression`) plus operational addenda for station state/occupancy (T32), paired cue/maturation (T33), signed biaxial strain/axis polarity (T34), and branch-resolved maturation/edema fraction (T35) — and decide whether any physical quotation or co-development scope is desired.
4. **Jurisdiction, facility, and ownership-route boundary (U06 / U09):** Either supply owner constraints (`country`, `state`, `cash_budget_next_12_months`) or confirm continued non-operational hobby/learning research scope.
5. **Re-check suppressed public datasets:** Check whether `GSE263528` (`PRJNA1097989`) SRA runs or peer-reviewed versions of Gurhan et al. / Tan et al. have been released with unit-linked tables.

## Closing

No biological or clinical gate advances; no purchase, procurement, external contact, or supported completion forecast is authorized. This review is AI-assisted planning work, not independent scientific review.
