# CHOP EXTEND Circuit-Resistance & Sub-600g Human Outcomes Forensic Audits (Cao 2025 & Jernej 2026)

**Date:** 2026-12-06  
**Project context:** Personal hobby and learning project developed with substantial assistance from AI coding tools. Original authors, publishers, and open-access datasets are credited below (`CC BY 4.0` / `CC BY-NC-ND 4.0`).  
**Status:** AI-assisted candidate forensic audits awaiting independent human scientific review (`human_review: pending`, `evidence_md_promoted: false`). [EVIDENCE.md](EVIDENCE.md) is **unchanged**, no authors have been contacted, and no biological or clinical gate (`G1`–`G8`) advances. All raw NCBI/Europe PMC JATS XML bytes remain strictly inside gitignored local `artifacts/` and are never redistributed in Git.

---

## 1. Scope & Relevance to G3 / G4 / G5 / T35

Wave 9 audits two open-access (`CC BY 4.0`) peer-reviewed primary studies that complete the Wave 6–9 CHOP EXTEND ovine trilogy and extend the human periviable baseline from initial NICU stabilization through NICU discharge and 2–3 year Bayley-III neurodevelopmental follow-up:

1. **Cao et al. (2025, *Prenatal Diagnosis*, `PMC12137034`):** Acute incremental auto-Hoffman circuit-resistance clamping in `7` CHOP EXTEND fetal lambs (`90–95 dGA` inclusion, cannulation `0.86 ± 0.05 kg`), audited across all **81** literal Table 1 cells (`9` thead + `72` tbody) via [src/wombmodels/cao_source.py](src/wombmodels/cao_source.py) (`audit-cao-source`) and indexed in [config/source_inventories/cao_2025_extend_circuit_resistance.json](config/source_inventories/cao_2025_extend_circuit_resistance.json).
2. **Jernej et al. (2026, *Pediatric Research*, `PMC12956549`):** Single-center retrospective GA-, sex-, and birth-year-matched human cohort of `103` SGA vs `103` AGA neonates born `<= 600 g` (`186` NICU admissions → `112 <10th` percentile → `103` matched pairs → `58/88` survivors → `38/67` 2–3 year Bayley-III follow-up), audited across all **252** literal cells (`12` thead + `240` tbody across Tables 1–3) via [src/wombmodels/jernej_source.py](src/wombmodels/jernej_source.py) (`audit-jernej-source`) and indexed in [config/source_inventories/jernej_2026_sub600g_sga_outcomes.json](config/source_inventories/jernej_2026_sub600g_sga_outcomes.json).

---

## 2. Audit 1 — Cao et al. (2025, *Prenatal Diagnosis*, `PMC12137034`)

- **Citation:** Cao H, Davey MG, Young K, Tian Z, Kosaka S, Varela MF, Flake AW, Rychik J. *Experimental Impact of Increasing Circuit Resistance in the Artificial Womb.* Prenatal Diagnosis. 2025;45(6):795–804.  
  DOI: https://doi.org/10.1002/pd.6802 | PMID: `40261201` | PMCID: `PMC12137034` | License: `CC BY 4.0`
- **Local SHA-256 Pin (untracked):** `artifacts/cao-2025-extend-circuit-resistance-2026-12-06/PMC12137034.fullTextXML.xml` (`74,755` bytes; `SHA-256: 050099e45633a22074b1694d8323a9115c233f219ee3b23bc59b1e819b101b5d`).
- **Extracted Scope (`artifacts/cao-2025-audit-2026-12-06`):** `81` literal Table 1 cells (`9` thead + `72` tbody across Lambs `#1–#7` and `Mean ± SD`), `35` individual-lamb observations (`5` metrics × `7` lambs), `7` same-lamb `before_after` `measurement_pairs` (`weight_at_cannulation` → `weight_at_study`, `+0.02` to `+0.05 kg`, `+2.17%` to `+6.17%`, `16.7–20.0 g/d` over `1–3 d`), and `1` `cohort_coverage` block (`cohort_window_status = "unresolved"`, `disposition_completeness = "partial"`, `post_selection_only`).

### Table 1 Exact Sample Mean ± SD Reconciliation (`n = 7` Lambs)

| Table 1 Metric | n | Exact Recomputed (`mean ± SD`, `n - 1`) | Printed `Mean ± SD` | 2dp Match |
| --- | ---: | --- | --- | --- |
| Gestational age at study, days | 7 | `94.0000 ± 1.1547` (`92–95`) | `94.00 ± 1.15` | `True` |
| Days on EXTEND when study performed, days | 7 | `2.1429 ± 0.8997` (`1–3`) | `2.14 ± 0.90` | `True` |
| Weight at study, kg | 7 | `0.8971 ± 0.0502` (`0.80–0.94`) | `0.90 ± 0.05` | `True` |
| Weight at cannulation, kg | 7 | `0.8586 ± 0.0488` (`0.78–0.92`) | `0.86 ± 0.05` | `True` |
| Length of run, days | 7 | `16.4286 ± 8.0178` (`4–26`) | `16.43 ± 8.02` | `True` |

### Five Programmatic Forensic Checks

1. **Exact Table 1 Mean ± SD Arithmetic (`5/5` numeric rows):**
   All five numeric Table 1 rows match recomputed sample `mean ± SD` (`n - 1`) to 2 decimal places (`exact_2dp_match = True`).
2. **Post-Selection Cohort & Protocol Deviations (`post_selection_only`):**
   Methods states inclusion required gestational age `90–95 days` and survival for a minimum of `3 days` on EXTEND with intent to maintain on circuit up to `28 days`, yet the pre-Day-3 all-start cannulated denominator is undisclosed (`cohort_window_status = "unresolved"`, `disposition_completeness = "partial"`). Furthermore, `4/7` included lambs (`#2`, `#3`, `#4`, `#6`) were studied on Day 1 or Day 2 despite the `>= 3 days` rule, `2/7` (`#2` at `7 d`, `#4` at `4 d`) died prematurely from cord spasm and bleeding, and `0/7` reached the `28 d` protocol intent (range `4–26 d`).
3. **Empirical T35 Shunt-Redistribution & Flat-HR Masking:**
   Measured circuit flows across ~15-minute auto-Hoffman clamping states (`253 ± 3`, `223 ± 4`, `199 ± 2`, and `301 ± 4 mL/min/kg`) reduced combined cardiac output (`CCO`: `556 ± 54 → 522 ± 55 → 482 ± 48 mL/min/kg`; State 4 `591 ± 54 mL/min/kg`) and right ventricular output (`RVCO`: `347 ± 39 → 312 ± 42 → 295 ± 42 mL/min/kg`) alongside ductus arteriosus flow (`207 → 164`), whereas `LVCO` stayed preserved until `200 mL/min/kg` (`209 ± 24 → 210 ± 19 → 187 ± 17 mL/min/kg`), middle cerebral artery pulsatility index (`MCA PI`) remained flat (`0.66 ± 0.09` to `0.73 ± 0.13`), and heart rate showed no significant change across states.
4. **Omitted Supplementary Tables & JATS XML Defects:**
   Supporting Information S1 (`Table S1` and `Table S2`) resides only in external Wiley file `PD-45-795-s001.docx` (omitted from the PMC JATS XML; Data Availability states raw data are not yet publicly available). The JATS XML preserves four literal typesetting/concatenation defects (`2Increase`, `State 2225`, `State 3200`, `State 4300`).
5. **Single Unblinded Sonographer & Vitara Biomedical COI:**
   All fetal echocardiographic examinations were acquired by one unblinded investigator (`HC`) across ~15-minute clamping holds without chronic steady-state holds or pre-cannulation in-utero baselines; Alan Flake and Marcus Davey declare Vitara Biomedical patents, option shares, employment (Davey), paid consulting, and Sponsored Research Agreement (Flake).

---

## 3. Audit 2 — Jernej et al. (2026, *Pediatric Research*, `PMC12956549`)

- **Citation:** Jernej R, Fuiko R, Binder J, Kiss H, Klebermass-Schrehof K, Grill A, Berger A, Goeral K. *Impact of being small for gestational age in neonates born below 600 g birth weight.* Pediatric Research. 2026;99(2):567–572.  
  DOI: https://doi.org/10.1038/s41390-025-04202-x | PMID: `40550891` | PMCID: `PMC12956549` | License: `CC BY 4.0`
- **Local SHA-256 Pin (untracked):** `artifacts/jernej-2026-sub600g-sga-outcomes-2026-12-06/PMC12956549.fullTextXML.xml` (`99,608` bytes; `SHA-256: a4a64721c4801333e32bbec2ad629995ccf5b1c58a896a67b27140783bdf633c`).
- **Extracted Scope (`artifacts/jernej-2026-audit-2026-12-06`):** `252` literal table cells (`12` thead + `240` tbody across Table 1: `64`, Table 2: `126`, Table 3: `62`), `62` group-level human `<= 600 g` SGA/AGA observations, and `6` `cohort_coverage` frames tracing the `186 → 112 → 103 → 58/88 → 38/67` and `74 → 37` cascades.

### Seven Programmatic Forensic Catches

1. **Hard FGR Follow-Up Impossibility (`38 > 37`):**
   Results states `50% (37/74)` of FGR neonates survived until discharge, yet Long-term outcome prints *"Within FGR patients, 39% (15/38) had favourable outcome and 15% presented with severe impairment"* — an arithmetic impossibility (`38 > 37` maximum FGR survivors, conflating total SGA Bayley-III follow-up `n = 38` with the FGR subset, plus non-integer `15% × 38 = 5.7`).
2. **Fourteen Undisclosed Percentage-Denominator / Rounding Mismatches Across Tables 1–2 (`7` Table 1, `7` Table 2):**
   Fourteen `count (pct%)` cells disagree with their column `n` (`103`, `58`, or `88`). Highlighted mismatches include Table 2 AGA `BPD` `'22 (31%)'` vs `22/88 = 25.00%` (`+6.0 pp` inflation, implied denominator `~71.0`), Table 2 SGA `BPD` `'30 (56%)'` vs `30/58 = 51.72%` (`+4.28 pp`, implied `~53.6`), Table 1 SGA `foetal distress` `'35 (47%)'` vs `35/103 = 33.98%` (`+13.02 pp`, implied `~74.5`), and Table 1 SGA `placental insufficiency` `'8 (11%)'` vs `8/103 = 7.77%` (implied `~72.7`).
3. **1:1 Sex-Matching Discordance & AGA Male Rounding Error:**
   Methods states SGA patients were matched `1:1` to AGA controls by gestational age, sex, and birth year, yet Table 2 prints `49 (48%)` SGA males vs `53 (52%)` AGA males (`4` discordant pairs), and `53/103 = 51.46%` rounds to `51%`, not `52%`.
4. **Table 3 Summary-Statistic Mislabeling & 15-Point Bayley-III Norm Shift:**
   Table 3 footnote declares *"Data are shown as n (%), median (IQR); Neurodevelopmental data is based on German norms"*, yet German Cognition, Language, and Motor rows print `mean ± SD` (`78 ± 15.8` vs `91 ± 20.5`; `74 ± 14.3` vs `83 ± 16.5`; `77 ± 18.1` vs `85 ± 17.5`) while American norms print `median (IQR)` (`93 (80–104)` vs `103 (93–110)`, `+15.0` Cognition, `+15.0` Language, and `+14.0` Motor points higher in SGA).
5. **Results Prose Table Mis-Citation & Cerebral Palsy Rounding Error:**
   Results cites survival as `(p < 0.001; Table 1)` when survival is tabulated in **Table 2**, and prints `6 AGA (10%)` for cerebral palsy whereas `6/67 = 8.96%` (rounds to `9%`).
6. **Long-Term Survivor Attrition & Omitted `Supplementary Table S1`:**
   `20/58 (34.5%)` SGA survivors and `21/88 (23.9%)` AGA survivors lack 2–3 year Bayley-III follow-up (`38` SGA and `67` AGA assessed). `Supplementary Table S1` is cited twice in Results while only `3` table-wraps (Tables 1–3) exist in the JATS XML.
7. **Weight-vs-GA Survival Paradox (`G4/G5`):**
   At matched GA (`25+5 wk`), SGA survival is `58/103 (56%)` vs AGA `88/103 (85%)`, whereas inside the `501–600 g` stratum (overlapping Naseh 2026's `536 ± 92 g`), AGA survival drops to `6/14 (43%)` (`median GA 23+4 wk`) vs `~77%` (`"34% higher"`) in SGA (`median GA 26+2 wk`) — separating maturational GA vulnerability from fetal growth restriction within fixed birthweight brackets.

---

## 4. Six-Study Synthesis: CHOP EXTEND Trilogy & Human Periviable Baselines

| Study (DOI / PMCID / License) | Model / Cohort | Key Quantitative Constraint | Forensic / Methodological Limits | G3 ↔ G4/G5 / T35 Implication |
| --- | --- | --- | --- | --- |
| **Kosaka et al. (2025)** https://doi.org/10.1097/mat.0000000000002624 (`PMC13608272`, PMID `41408546`, `CC BY-NC-ND 4.0`; [audit](KOSAKA_2025_HEPARIN_FREE_EXTEND_AUDIT_2026-12-06.md)) | Ovine CHOP EXTEND (`91–93 dGA`; `27` enrolled → `12` analyzed: `6` heparin vs `6` heparin-free) | Completer runs `21.2 ± 2.1 d` vs `19.0 ± 1.5 d`; heparin-free platelets `443.1 → 81 × 10^3/µL`, fibrinogen `<50 mg/dL` | `15/27 (55.6%)` pre-14 d deaths excluded (`Table S1` external); `0.25 IU/h` port heparin in "heparin-free"; CT `n=4` vs `n=6`; terminal euthanasia | High early circuit mortality, residual anticoagulation, and consumptive coagulopathy without neonatal transition |
| **Castaldi et al. (2025)** https://doi.org/10.3389/fmed.2025.1667607 (`PMC12696492`, PMID `41393128`, `CC BY 4.0`; [audit](CASTALDI_2025_EXTEND_CORD_TRACTION_AUDIT_2026-12-06.md)) | Ovine CHOP EXTEND (`N = 3` lambs, `29` cord-traction trials) | ANS-immature (`<110 dGA`, `n=5`) traction drops flow (`308 → 291 mL/min`) and `DO2` (`25.6 → 23.4 mL/min/kg`) without `FHR` surge | `N = 3` pseudoreplication; `[min–max]` mislabeled `"95% CI"`; `2×` `p`-value mismatch (`0.007` vs `0.014`); `t² ≠ ANOVA` | Autonomic immaturity exposes umbilical flow and `DO2` to mechanical traction instability (**G3 / T34**) |
| **Cao et al. (2025)** https://doi.org/10.1002/pd.6802 (`PMC12137034`, PMID `40261201`, `CC BY 4.0`; [module](src/wombmodels/cao_source.py)) | Ovine CHOP EXTEND (`N = 7` lambs, `92–95 dGA`, `0.86 ± 0.05 kg` at cannulation) | Clamping flow `253 → 199 mL/min/kg` drops `CCO` (`556 → 482`) & `RVCO` (`347 → 295`); `LVCO` holds until `200`; flat `HR` & `MCA PI` (`0.66–0.73`) | Undisclosed pre-Day-3 denominator (`post_selection_only`); `4/7` studied Day 1–2; `0/7` reached `28 d`; external `Table S1/S2`; Vitara COI | Empirical **T35** right-to-left shunt redistribution with flat-HR and brain-sparing masking (**G3**) |
| **Hoyos Banchon et al. (2025)** https://doi.org/10.3389/fbioe.2025.1663442 (`PMC12583208`, PMID `41194980`, `CC BY 4.0`; [audit](AP_CANNULATION_AND_PERIVIABLE_BASELINE_AUDITS_2026-12-06.md)) | Term human umbilical cords *ex vivo* (`37.00–39.71 wk`, `3,343.3 g`, `67` harvested → `15` validated) | `ΔpTotal = 52–211 mmHg` (mean `116.5`); `VAA` cuts `ΔpA` `-57%` vs `VA`; `5/67` (`7.5%`) full `VAA` ECMO | Cord `#11` failed pressure; `2.5` vs `2.45 min` discrepancy; off-7th GA `#8/#15`; non-pulsatile + papaverine | Term cords are `~6.2×` heavier than `22–23 wk` humans yet exhibit supraphysiological circuit resistance |
| **Naseh et al. (2026)** https://doi.org/10.1038/s41390-025-04186-8 (`PMC13221281`, PMID `40533504`, `CC BY 4.0`; [audit](AP_CANNULATION_AND_PERIVIABLE_BASELINE_AUDITS_2026-12-06.md)) | Human `22–23 wk` periviable NICU (`80` born → `75` analyzed; Uppsala) | Birth weight `536 ± 92 g` (`22w: 499 g`, `23w: 576 g`); `UVC 5.3–5.6 cm`, `UAC 5.8–10.0 cm`; `52%` survival | `Tab2` `36 ≠ 39` survivors; `BPD 4 (5)` impossibility; `Tab4` `'NA*'` contradiction; `90%` initial `UVC` malposition | Defines true `22–23 wk` human mass and umbilical-vessel depth baseline (**G4 / G5**) |
| **Jernej et al. (2026)** https://doi.org/10.1038/s41390-025-04202-x (`PMC12956549`, PMID `40550891`, `CC BY 4.0`; [module](src/wombmodels/jernej_source.py)) | Human `<=600 g` SGA vs matched AGA (`186 → 112 → 103` pairs, `22+0–31+1 wk`; Vienna) | Matched-GA survival `56%` SGA vs `85%` AGA; `501–600 g` AGA `43%` (`23+4 wk`) vs SGA `~77%` (`26+2 wk`); 2–3 yr Bayley-III | FGR `38 > 37` impossibility; `14` denominator mismatches (`+6.0 pp` AGA BPD); `1:1` sex mismatch (`49` vs `53`); `+15 pt` Bayley-III norm shift; missing `Table S1` | Separates GA-driven periviable mortality (`501–600 g` AGA) from FGR/SGA survival & neurodevelopmental burden (**G4 / G5**) |

**Bottom line:** Across the three CHOP EXTEND ovine studies (`Kosaka 2025`, `Castaldi 2025`, `Cao 2025`), preclinical circuit support exhibits severe pre-analysis attrition or undisclosed starting denominators, `0/7` 28-day completion in the resistance cohort, consumptive coagulopathy without systemic heparin, autonomic flow/`DO2` drop under cord traction, and shunt-mediated `RVCO`/`CCO` reduction masked by flat `HR` and `MCA PI` (**T35**). Placed alongside the three human benchmarks (`Hoyos Banchon 2025`, `Naseh 2026`, `Jernej 2026`), term *ex vivo* cord benches (`~3.34 kg`, `52–211 mmHg`) remain separated from `<=600 g` / `22–23 wk` human infants (`536 ± 92 g`, high UVC malposition, GA-vs-SGA survival divergence, and incomplete Bayley-III follow-up). None of these candidate audits modifies `EVIDENCE.md` or advances any biological/clinical gate (`G1`–`G8`).

---

## 5. Reproduction Commands

```sh
PYTHONPATH=src python3 -B -m wombmodels audit-cao-source \
  --source artifacts/cao-2025-extend-circuit-resistance-2026-12-06/PMC12137034.fullTextXML.xml \
  --out artifacts/cao-2025-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/cao-2025-audit-2026-12-06 --strict

PYTHONPATH=src python3 -B -m wombmodels audit-jernej-source \
  --source artifacts/jernej-2026-sub600g-sga-outcomes-2026-12-06/PMC12956549.fullTextXML.xml \
  --out artifacts/jernej-2026-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/jernej-2026-audit-2026-12-06 --strict
```
