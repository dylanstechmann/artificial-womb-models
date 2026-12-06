# Artificial-Placenta Umbilical Cannulation & Periviable Human Baseline Forensic Audits (Hoyos Banchon 2025 & Naseh 2026)

**Date:** 2026-12-06  
**Status:** AI-assisted candidate forensic audits awaiting independent human scientific review (`human_review: pending`, `evidence_md_promoted: false`). [EVIDENCE.md](EVIDENCE.md) is **unchanged**, no authors have been contacted, and no biological or clinical gate (`G1`–`G8`) advances. All raw NCBI PMC JATS XML bytes remain strictly inside gitignored local `artifacts/` and are never redistributed in Git.

---

## 1. Scope & Relevance to G3 / G4 / G5 / T35 / U05

Wave 8 audits two open-access (`CC BY 4.0`) human umbilical-cannulation and periviable neonatal-access cohorts that directly bound the physical, anatomical, and all-start attrition constraints linking artificial-placenta (`AP` / `AAPT`) umbilical circuit bench models (**G3 / U05**) to `22–23 wk` human periviable clinical baselines (**G4 / G5**):

1. **Hoyos Banchon et al. (2025, *Frontiers in Bioengineering and Biotechnology*, `PMC12583208`):** Ex vivo autologous blood-perfused human term umbilical cord ECMO cannulation validation (`67` cords harvested → `15` validation cords, `14` pressure-measured), audited across all **120** literal Table 1 tbody cells via `src/wombmodels/hoyos_banchon_source.py` (`audit-hoyos-banchon-source`).
2. **Naseh et al. (2026, *Pediatric Research*, `PMC13221281`):** Single-center retrospective cohort of standardized endotracheal tube (`ETT`) and umbilical arterial/venous catheter (`UAC`/`UVC`) placement in infants born at `22+0` to `23+6` weeks gestation (`80` born → `75` analyzed: `22w n = 39`, `23w n = 36`), audited across all **155** literal Table 1–4 cells via `src/wombmodels/naseh_source.py` (`audit-naseh-source`).

---

## 2. Audit 1 — Hoyos Banchon et al. (2025, *Front. Bioeng. Biotechnol.*, `PMC12583208`)

- **Citation:** Hoyos Banchon C, Heyer J, van Haren JS, Orlikowsky T, Steinseifer U, Jansen SV, Schoberer M. *Reperfused human umbilical cords as an ex vivo model for ECMO cannulation in artificial placenta technology.* Front. Bioeng. Biotechnol. 2025;13:1663442. DOI: https://doi.org/10.3389/fbioe.2025.1663442 | PMID: `41194980` | PMCID: `PMC12583208` | License: `CC BY 4.0`.
- **Local SHA-256 Pin (untracked):** `artifacts/hoyos-banchon-2025-umbilical-ecmo-2026-12-06/PMC12583208.fullTextXML.xml` (`88,894` bytes; `SHA-256: 858dff05b9797e9b9d31c2165b363287470b78bfbfc65619db7dbd59ce3de9bb`).
- **Extracted Scope:** `120` literal Table 1 tbody cells (`15` cords × `8` columns), `57` individual-cord observations (`15` birth weights + `42` pressure-loss endpoints across `14` measured cords), `14` same-cord `interface_sides` `measurement_pairs` (`ΔpV` ↔ `ΔpA`), and `2` complete `cohort_coverage` blocks (`67 → 15 + 52` harvesting; `15 → 5 + 5 + 5` secondary ECMO cannulation).

### Programmatic Forensic Checks

1. **Exact Pressure-Drop Additivity & VA vs. VAA Resistance Split (`14/14` Measured Cords):**
   Every measured cord (`#1–10`, `#12–15`) satisfies exact `ΔpV + ΔpA == ΔpTotal` (total range `52–211 mmHg`, mean `116.5 mmHg`). Recomputed sample statistics match Results rounded text (`ΔpA = 50.93 ± 27.70 mmHg` vs printed `51 ± 27 mmHg`; `ΔpV = 65.57 ± 24.64 mmHg` vs printed `66 mmHg ±24 mmHg`). Dual-artery cannulation (`VAA`, `n = 9` measured) lowers mean arterial loss from `80.2 mmHg` (`VA`, `n = 5`, mean `ΔpTotal = 145.0 mmHg`) to `34.7 mmHg` (`mean ΔpTotal = 100.7 mmHg`, `-56.8%` arterial pressure drop).
2. **Severe All-Start Harvesting & Secondary ECMO Attrition:**
   - **Harvesting cascade (`n = 67`):** `20` (`29.8%`) excluded for length `<15 cm` + `2` (`3.0%`) maternal infection + `2` (`3.0%`) handling mistakes → `43` terminally cannulated − `28` preliminary training = `15` (`22.4%` of `67`) in the validation study, with `14` (`20.9%` of `67`) pressure-measured.
   - **Secondary `8 Fr` ECMO cannulation (`n = 15`):** `5` full `VAA` (`33%`; **`7.5%` of `67` harvested**) + `5` partial `VA` (`33%`) + `5` failed (`33%`), with `9/10` achieving `70 ± 10 mL/min` at `49.6 ± 2.8 mmHg`.
3. **Cord `#11` Failed Pressure Literal & Off-Seventh GA Decimals:**
   Cord `#11` (`2,970 g`, `37.00 wk`, `F`, `VAA`) preserves exact pressure literals `('--', '--', '')`, matching Results prose (*"In one experiment (No. 11), the pressure measurement failed"*). Among gestational-age values, `13/15` cords match exact `n/7` week fractions within `0.005`, whereas Cord `#8` (`39.27 wk` vs `2/7 = 0.29`) and Cord `#15` (`38.83 wk` vs `6/7 = 0.86`) deviate by `0.0157` and `0.0271` weeks respectively.
4. **Results-vs-Discussion Cannulation Time Discrepancy & Term-to-Periviable Scale Gap:**
   Results states *"the maximum recorded cannulation time was 9.4 min, and the minimum cannulation time was 2.5 min"*, whereas Discussion states *"The fastest cannulation time was measured to be 2.45 min for all three vessels, showing that the required maximum duration of 3 min for cannulation is feasible."* Moreover, all `15` cords are term cesarean specimens (`37.00–39.71 wk`, mean birth weight `3,343.3 ± 487.8 g` — **`~6.2×`** the `536 g` `22–23 wk` human baseline) perfused under continuous non-pulsatile flow with `2.5%` papaverine, `15,000 IU/L` heparin, cable-tie fixation, and supraphysiological circuit pressure drops (`52–211 mmHg` vs `~30–40 mmHg` mid-gestation fetal MAP).

---

## 3. Audit 2 — Naseh et al. (2026, *Pediatric Research*, `PMC13221281`)

- **Citation:** Naseh N, Wallström L, Sindelar R, Ågren J. *Standardized endotracheal tube and intravascular access placement in infants born at 22-23 weeks gestation.* Pediatric Research. 2026. DOI: https://doi.org/10.1038/s41390-025-04186-8 | PMID: `40533504` | PMCID: `PMC13221281` | License: `CC BY 4.0`.
- **Local SHA-256 Pin (untracked):** `artifacts/naseh-2026-periviable-22-23wk-2026-12-06/PMC13221281.fullTextXML.xml` (`90,847` bytes; `SHA-256: 9ccab5a7964bd916027ea2608a5b4a630306418d8e7c4a661863a01cb10f527e`).
- **Extracted Scope:** `155` literal table cells across `Table 1` (`59` data cells: `56` `tbody` + `3` misplaced `thead` cells), `Table 2` (`43` `tbody` cells), `Table 3` (`22` `tbody` cells), and `Table 4` (`31` `tbody` cells), `25` group-level human periviable observations (`mean_sd` birth weights + `median_iqr` respiratory/depth metrics), and `1` complete `80 → 75 + 5` `cohort_coverage` block.

### Seven Programmatic Forensic Catches

1. **Table 2 Survivor-Count Contradiction (`36 ≠ 39`):**
   In `Table 2` under `All infants (n = 72)`, `Survived` sums `31` (`Correct† n = 61`) + `5` (`Deep n = 11`) = **`36`**, yet the immediately following subgroup header prints **`Surviving infants (n = 39)`** — carrying over Table 1's full-cohort `39/75` survivors and proving all `3` infants missing initial ETT radiographs survived.
2. **Table 2 BPD Grade 3 Denominator Impossibility (`'4 (5)'`):**
   Under `Surviving infants (n = 39)`, `Bronchopulmonary dysplasia, grade 3` prints **`4 (5)`**. No plausible subgroup denominator produces `5%` (`4/31 = 12.9%`, `4/36 = 11.1%`, `4/39 = 10.3%`, `4/61 = 6.6%`) — `5%` only comes from `4/75 = 5.3%`, dividing by the entire cohort including `36` dead infants.
3. **Table 4 vs. Table 2 Direct BPD Contradiction:**
   `Table 4` prints **`NA*`** for `Bronchopulmonary dysplasia, grade 3` with footnote **`*No infant had BPD (grade 3).`**, directly contradicting Table 2's `4` grade-3 BPD cases (`0` occurred only in the `Deep` arm).
4. **Table 1 Surgical NEC Undisclosed Denominator:**
   `Table 1` prints `Necrotizing enterocolitis (surgical)` as **`11 (16)`**, whereas `11 / 75 = 14.67%` (`15%`), implying an undisclosed missing-data denominator of `~69`.
5. **Table 2 Apgar `<4` Rounding Truncation & Sum Check:**
   `Table 2` prints `Apgar <4 at 10 min.` as **`15 (24)`** for `Correct† (n = 61)`, where `15/61 = 24.59%` (truncated/rounded down to `24%` instead of `25%`), and `15 + 2 = 17` vs Table 1's `19 (25)` (leaving `2` of the `3` missing-ETT infants with Apgar `<4`).
6. **XML Misplaced `<thead>` Row & Statistical/Reporting Defects:**
   - `Table 1` places data row `['Demography', 'Preeclampsia', '3 (4)']` inside `<thead>` instead of `<tbody>` (preserved with `section="thead"` in `table1_source_cells.csv`).
   - `Table 2` marks column `P^` with `^Mann-Whitney U-test` even on binary proportions (`22 weeks' gestation`, `Apgar <4`, `Survived`, `BPD grade 3`) and pools `Correct (54) + High (7)` into `Correct† (n = 61)`.
   - `Table 3` omits per-row sample sizes `n` and prints single-number IQR `'5.5 (5.5)'` (`22 wk` ETT depth).
7. **High UVC Malposition (`90%`) & Exact Birth-Weight Weighted Mean Reconciliation:**
   - Results reports `70` UVCs placed with `2` superficial + `11` liver + `50` deep = **`63/70 (90%)` initial malposition/deep** (and only `21/66 [32%]` initially correct UACs) under the standardized `6 cm` protocol.
   - Weighted birth-weight mean reconciles cleanly: `(39 × 499 + 36 × 576) / 75 = 535.96 g` vs Table 1 `'536 ± 92'` (and `(61 × 542 + 11 × 485) / 72 = 533.29 g` vs `536 g`).

---

## 4. Five-Study G3 ↔ G4/G5 Synthesis (Umbilical Cannulation & Periviable Access)

| Study (DOI / PMCID) | Model / Cohort | Key Quantitative Constraint | Forensic / Methodological Limits | G3 ↔ G4/G5 Implication |
| --- | --- | --- | --- | --- |
| [**Hoyos Banchon et al. (2025)**](https://doi.org/10.3389/fbioe.2025.1663442) (`PMC12583208`, `CC BY 4.0`) | Term human umbilical cords *ex vivo* (`37.00–39.71 wk`, `3,343.3 g`, `67` harvested → `15` validated) | `ΔpTotal = 52–211 mmHg` (mean `116.5`); `VAA` cuts `ΔpA` `-57%` vs `VA`; `5/67` (`7.5%`) full `VAA` ECMO | Cord `#11` pressure failed; `2.5` vs `2.45 min` discrepancy; off-7th GA `#8/#15`; non-pulsatile + papaverine | Term cords give `~6.2×` larger donor mass and still suffer supraphysiological resistance and high all-start attrition |
| [**Heyer et al. (2026)**](https://doi.org/10.3389/fbioe.2026.1860486) (`PMC13593832`, `CC BY 4.0`) | Term human umbilical cords *ex vivo* (`37+0–39+3 wk`, `n = 14`: `7` blood, `7` saline) | `180 min` flow at `70 mL/min`; cord outer diameter expands `1.34 ± 0.25×` (`12.0 → 15.7 mm`) | `2/7` blood-group cords terminated by umbilical hematoma; `5/14` anatomical irregularities; pressure tables in external PDF | Reperfusion edema and hematoma formation limit sustained *ex vivo* blood-circuit duration even in term cords |
| [**Römer et al. (2026)**](https://doi.org/10.3389/fphys.2026.1928360) (`PMC13635895`, `CC BY 4.0`) | Mechanistic review of postnatal human umbilical-vessel closure | Synthesizes Wharton's jelly swelling, vasoconstriction, and patency strategies | Narrative review (`0` XML tables); no primary clinical survival dataset | Explains rapid postnatal spasm/closure window constraining `≤3 min` AP cannulation |
| [**Castaldi, Davey, Flake et al. (2025)**](https://doi.org/10.3389/fmed.2025.1667607) (`PMC12696492`, `CC BY 4.0`) | Ovine CHOP EXTEND fetal lambs (`N = 3` lambs, `29` cord-traction trials) | ANS-immature traction drops circuit flow (`308 → 291 mL/min`) and `DO2` (`25.6 → 23.4 mL/min/kg`) without `FHR` compensation | `N = 3` pseudoreplication; `[min–max]` mislabeled `"95% CI"`; `2×` `p`-value mismatch (`0.007` vs `0.014`) | Immature autonomic compensation exposes umbilical circuit flow to mechanical traction instability (**G3**) |
| [**Naseh et al. (2026)**](https://doi.org/10.1038/s41390-025-04186-8) (`PMC13221281`, `CC BY 4.0`) | Human `22–23 wk` periviable NICU cohort (`80` born → `75` analyzed; Uppsala) | Birth weight `536 ± 92 g` (`22w: 499 g`, `23w: 576 g`); accurate `UVC 5.3–5.6 cm`, `UAC 5.8–10.0 cm`; `52%` survival | `Tab2` `36 ≠ 39` survivors; `BPD 4 (5)` denominator impossibility; `Tab4` `'NA*'` contradiction; `90%` initial `UVC` malposition | Defines true `22–23 wk` human mass/anatomy target (`~500–576 g`), demonstrating why term-cord `AP` benches overestimate access margin (**G4/G5**) |

**Bottom line:** Together these five audited sources show a sharp translational gap between **term human ex vivo cord benches** (`~3.34 kg`, high attrition `5/67` full VAA, hematoma/vasospasm, supraphysiological `52–211 mmHg` resistance), **ovine AP traction physiology** (`N = 3` uncompensated immature `DO2` drops), and **actual 22–23 wk periviable human anatomy** (`536 ± 92 g`, `90%` initial UVC malposition at `6 cm`). None of these candidate audits modifies `EVIDENCE.md` or advances any biological/clinical gate (`G1`–`G8`).
