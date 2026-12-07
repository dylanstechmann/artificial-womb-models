# 2026 Human Fetal–Placental Vascular & MRI Forensic Source Audits (Baldauf 2026 & Çanga 2026)

**Date:** 2026-12-06  
**Status:** AI-assisted candidate forensic audits awaiting independent human scientific review (`human_review: pending`, `evidence_md_promoted: false`). [EVIDENCE.md](EVIDENCE.md) is **unchanged**, no authors have been contacted, and no biological or clinical gate (`G1`–`G8`) advances. All raw NCBI PMC JATS XML bytes remain strictly inside gitignored local `artifacts/` and are never redistributed in Git.

---

## 1. Scope & Relevance to T35 / U04 / U05 / G3

Wave 7 audits two open-access (`CC BY 4.0`) 2026 human *in-vivo* placental-vascular and fetal-organ cohorts that directly illuminate the repository's **T35** vascular shunt-redistribution / boundary-blindness counterexample ([SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md](SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md)) and open uncertainties **U04 / U05 / G3**:

1. **Baldauf et al. (2026-01-07, *Pediatric Research*, `PMC13672080`):** Two-center human 3rd-trimester fetal brain MRI (`24–38 wk`) paired with blinded Amsterdam-criteria clinical placental pathology (`N = 121`: `76` CHD, `45` Non-CHD), audited across all **282** literal tbody cells via `src/wombmodels/baldauf_source.py` (`audit-baldauf-source`).
2. **Çanga et al. (2026-07-19, *Diagnostics*, `PMC13409101`):** Prospective `1:1` case-control human 3rd-trimester ultrasound cohort (`N = 160`: `80` AGA, `80` late-onset FGR) mapping intrahepatic umbilical–portal venous shunting geometry (`T / X / H` anastomosis types) against conventional Doppler (`UA-PI`, `MCA-PI`, `CPR`), umbilical-artery pH, and composite adverse perinatal outcome (`CAPO`), audited across all **334** literal tbody cells via `src/wombmodels/canga_source.py` (`audit-canga-source`).

*(Pre-audit screening also confirmed that Roelofsen et al. 2026 [`PMC13453992`] was already audited in [ROELOFSEN_SURFACE_AREA_LINEAGE_2026-10-10.md](ROELOFSEN_SURFACE_AREA_LINEAGE_2026-10-10.md), and `PMC13532164` carries an "All rights reserved / no TDM" restriction; both were excluded to avoid duplication and license violations.)*

---

## 2. Audit 1 — Baldauf et al. (2026, *Pediatric Research*, `PMC13672080`)

- **Citation:** Baldauf C, Rosas V, Zamiara P, Reynolds WT, Wang S, Tran N, Ceschin R, Wilson ML, et al. *Placental hypoplasia and vascular malperfusion are associated with reduced brain volumes in fetal congenital heart disease.* Pediatric Research. 2026-01-07. DOI: https://doi.org/10.1038/s41390-025-04698-3 | PMID: `41501411` | PMCID: `PMC13672080` | License: `CC BY 4.0`.
- **Local SHA-256 Pin (untracked):** `artifacts/baldauf-2026-placenta-brain-mri-2026-12-06/PMC13672080.fullTextXML.xml` (`147,283` bytes; `SHA-256: ea4fbba1452bd17b5a72e8c3d0643108a551c58b0a0b21d33952d33ac0cb1dd7`).
- **Extracted Scope:** `282` literal tbody cells (`Table 1: 145`, `Table 2: 60`, `Table 3: 77`), `24` validated continuous `mean_sd` observations, and `1` complete `121 → 76 + 45` `cohort_coverage` block (`audit-baldauf-source` + `validate-observations`).

### Programmatic Forensic Catches

1. **Systematic 100×–1,000× Table 3 Typesetting Corruption (15 of 33 Regression Betas):**
   Across Table 3 (`Main effect of placental lesions on total fetal intracranial volume [ICV] in mm³`), **15 negative regression coefficients drop their decimal point after the leading minus sign** — converting `~17–29 mL` fetal brain volume differences into physically impossible **`-1.01 L` to `-2.88 L`** volume losses (roughly `3–10×` larger than an entire 32-week human fetal skull of `~250–350 mL`):

   | Table 3 Row (Placental Lesion) | Main Effect Beta (`p`) | Cohort Beta (`p`) | Interaction Beta (`p`) | Missing-Decimal Cells |
   | --- | --- | --- | --- | --- |
   | Placental weight percentile | `3.31 × 10²` (`0.041*`) | **`−256 × 10³`** (`0.780`) | **`−0371`** (`0.999`) | 2 (`−2.56 × 10³`, `−0.371` expected) |
   | Placental hypoplasia | **`−172 × 10⁴`** (`0.099`) | **`−136 × 10³`** (`0.873`) | `−6.02 × 10³` (`0.650`) | 2 (`−1.72 × 10⁴`, `−1.36 × 10³` expected) |
   | Placental efficiency | `8.11 × 10²` (`0.869`) | `1.06 × 10⁴` (`0.793`) | **`−196 × 10³`** (`0.727`) | 1 (`−1.96 × 10³` expected) |
   | Any pathology present | **`−229 × 10⁴`** (`0.047*`) | **`−228 × 10⁴`** (`0.044*`) | `2.95 × 10⁴` (`0.037*`) | 2 (`−2.29 × 10⁴`, `−2.28 × 10⁴` expected) |
   | Acute chorioamnionitis | `7.70 × 10³` (`0.515`) | **`−128 × 10²`** (`0.987`) | **`−152 × 10⁴`** (`0.352`) | 2 (`−1.28 × 10²`, `−1.52 × 10⁴` expected) |
   | Any vascular malperfusion | **`−288 × 10⁴`** (`0.026*`) | **`−963 × 10³`** (`0.204`) | `2.74 × 10⁴` (`0.086`) | 2 (`−2.88 × 10⁴`, `−9.63 × 10³` expected) |
   | Maternal Vascular Malperfusion | **`−163 × 10⁴`** (`0.270`) | `−4.58 × 10³` (`0.525`) | `−0.357` (`0.999`) | 1 (`−1.63 × 10⁴` expected) |
   | Fetal vascular malperfusion | `−4.16 × 10⁴` (`0.028*`) | `−8.57 × 10³` (`0.223`) | `5.07 × 10⁴` (`0.021*`) | 0 (all decimals intact) |
   | Chorangiosis | **`−101 × 10⁴`** (`0.410`) | **`−994 × 10³`** (`0.211`) | `2.47 × 10⁴` (`0.115`) | 2 (`−1.01 × 10⁴`, `−9.94 × 10³` expected) |
   | Villitis of unknown etiology | `1.07 × 10⁴` (`0.495`) | `−6.91 × 10²` (`0.923`) | **`−262 × 10⁴`** (`0.217`) | 1 (`−2.62 × 10⁴` expected) |

   The paper's own Results prose independently confirms the `10⁴ mm³` order of magnitude (`β = −2.51 × 10⁴`, `β = −2.1 × 10⁴`, `β = −1.9 × 10⁴`). All literal strings are preserved verbatim in `table3_source_cells.csv` without silent alteration.

2. **Discussion-vs-Results/Table 3 Interaction Sign Inversion:**
   In Table 3, `Any pathology present` prints Main Effect `−229 × 10⁴` (`−2.29 × 10⁴`, `p = 0.047*`) and positive Interaction `+2.95 × 10⁴` (`p = 0.037*`), and `Fetal vascular malperfusion` prints Main Effect `−4.16 × 10⁴` (`p = 0.028*`) and positive Interaction `+5.07 × 10⁴` (`p = 0.021*`). Results explicitly matches those signs: *"Any placental lesion (placenta found to have one or more lesion), among non-CHD subjects, predicted a lower total ICV (`β = –2.51 × 10⁴, p = 0.023`). **This finding was not seen in the CHD cohort.**"* Yet the Discussion inverts the sign, claiming *"The significant interaction term between any placental pathology and CHD may reflect diminished capacity in the CHD population for appropriate fetal compensation."*

3. **Complete Single-Site & MRI-Scanner Control Confounding (`p < 0.001`):**
   - **CHLA (3T Philips Ingenia):** `55/76 (72%)` CHD vs **`0/45 (0%)` Non-CHD controls**.
   - **UPMC (3T Siemens Skyra):** `21/76 (28%)` CHD vs **`45/45 (100%)` Non-CHD controls**.
   - Accompanied by severe baseline imbalances: Hispanic/Latino (`35%` CHD vs `0%` Non-CHD, `p < 0.001`), Maternal hypertensive disorder (`9.2%` CHD vs **`29%`** Non-CHD, `p = 0.005`), GA at MRI (`33.3` vs `31.9 wk`, `p = 0.011`), Male sex (`66%` vs `47%`, `p = 0.039`), and Genetic disorder (`11%` vs `0%`, `p = 0.025`).

4. **Clinically-Referred Control Selection Bias, Overlap Arithmetic & Weighted Means:**
   - Because entry required a clinical placental pathology report, **`67% (30/45)` of Non-CHD controls had placental pathology** (exceeding CHD's `61% [46/76]`), including `42%` placental hypoplasia and `29%` acute chorioamnionitis.
   - Vascular malperfusion overlap arithmetic reconciles exactly: `MVM (14: 7+7) + FVM (15: 11+4) − Any VM (28: 18+10) = 1` dual-lesion subject (`1` in Non-CHD, `0` in CHD).
   - All `8/8` Table 1–2 continuous overall means reconcile to weighted CHD/Non-CHD group means (`max |diff| = 0.076 g` on Placental Weight).
   - Verbatim editorial defects: Methods states `"median with interquartile range for categorical variables"` (Table 1 reports `n/N (%)`), and Results prints truncated `"lacental weight"`.

---

## 3. Audit 2 — Çanga et al. (2026, *Diagnostics*, `PMC13409101`)

- **Citation:** Çanga K, Ağaoğlu RT, Akbulut ÖV, Bağcı M, Özalp E, Özdemir MA, Oğuz Y, Yakut Yücel K. *Association of Fetal Intrahepatic Umbilical–Portal Anastomosis Type with Late-Onset Fetal Growth Restriction and Neonatal Outcomes.* Diagnostics. 2026-07-19;16(14):2253. DOI: https://doi.org/10.3390/diagnostics16142253 | PMID: `42510116` | PMCID: `PMC13409101` | License: `CC BY 4.0`.
- **Local SHA-256 Pin (untracked):** `artifacts/canga-2026-umbilical-portal-fgr-2026-12-06/PMC13409101.fullTextXML.xml` (`127,810` bytes; `SHA-256: a725ee87fad4df5caca9600aede502811be82f2090cf8c2de0fb89639f540106`).
- **Extracted Scope:** `334` literal tbody cells (`Table 1: 97`, `Table 2: 76`, `Table 3: 110`, `Table 4: 18`, `Table 5: 33`), `38` validated observations (`28` `median_iqr` + `10` `mean_sd`), and `1` complete `112 → 80 + 32` LO-FGR `cohort_coverage` block (`audit-canga-source` + `validate-observations`).

### Programmatic Forensic Catches

1. **Table 3 `Non-CAPO` Pre-Pregnancy BMI `Q3 = 39.43 kg/m²` Outlier Anomaly:**
   In Table 1, the combined late-onset FGR cohort (`n = 80`) prints pre-pregnancy BMI `27.72 (23.85–29.68)`. Splitting the exact same `80` mothers in Table 3 gives `CAPO (n = 28)` `27.92 (25.06–29.91)` and `Non-CAPO (n = 52)` **`27.37 (22.88–39.43)`** (`Mann–Whitney p = 0.254`) — a `+9.75 kg/m²` jump above the combined Q3 consistent with a single-digit `29.43 → 39.43` typo. Preserved verbatim without correction.
2. **Table 5 Case–Control Base-Rate Margin Fallacy:**
   Methods explicitly defines a `1:1` matched case–control sample (`80` LO-FGR vs `80` AGA = `50.0%` artificial FGR prevalence). Yet Table 5 and Results interpret uncalibrated logistic-regression margins (`T-shaped: 0.303`, `X-shaped: 0.696`, `H-shaped: 0.553` — virtually identical to raw case-control proportions `21/70 = 0.300`, `44/63 = 0.698`, `15/27 = 0.556`) as *"predicted probability of FGR"* and *"absolute risk differences"* (`+39.2 pp`, `+24.9 pp`), with `p < 0.001` testing the vacuous null `P(FGR) == 0`.
3. **Three Binary `Mann–Whitney U` Footnote Mismatches:**
   Table 1 Nulliparity (`0.633 a`), Table 2 Preterm birth (`0.133 a`), and Table 3 Nulliparity (`0.152 a`) all print footnote `a` (*Mann–Whitney U test*) on binary categorical count/percentage rows rather than chi-square (`c`).
4. **Unblinded Operator, Missing Header `n`, GA-at-Scan Confounding & Asymmetric Disposition:**
   - Methods explicitly admits *"the examiner was aware of the fetal biometry and Doppler findings and was not blinded to the clinical group"* when visually classifying `T / X / H` venous geometry.
   - Table 1 and Table 2 column headers omit `n = 80`; gestational age at scan differs by `+1.6 wk` (`33.6` vs `35.2 wk`, `p < 0.001`); all-start screening exclusions are reported for LO-FGR (`112 → 80 + 32`, `28.6%`) but not for AGA controls.
5. **Reconciled Arithmetic & Direct Human *In-Vivo* Signal for T35:**
   - Weighted `EFW` reconciles exactly (`(28 × 1901 + 52 × 1966) / 80 = 1943.25` vs Table 1 `1943 ± 360 g`), and all 4 crude ORs (`5.404`, `2.917`, `3.542`, `1.545`) closely match Table 4 `aOR`s (`5.269`, `2.845`, `3.341`, `1.513`).
   - Delivery umbilical-artery pH is indistinguishable between AGA and LO-FGR (`7.30 ± 0.10` vs `7.29 ± 0.08`, `p = 0.760`), and within LO-FGR standard arterial Doppler (`UA-PI 0.91 vs 0.91`, `p = 0.962`; `MCA-PI 1.46 vs 1.41`, `p = 0.650`; `CPR 1.63 vs 1.64`, `p = 0.875`) fails to distinguish `CAPO` (`n = 28`) from `Non-CAPO` (`n = 52`), while `X-shaped` intrahepatic umbilical–portal venous geometry (`71.4%` vs `46.2%`, Firth `aOR = 3.341`, `p = 0.049`) separates them — illustrating why boundary gas/arterial metrics alone remain blind to internal hepatic-vs-ductus venous flow partitioning (**T35**).

---

## 4. Cross-Study Human & Ovine Fetal Vascular Synthesis (T35 / U04 / U05 / G3)

| Study (DOI / PMCID) | Species & GA Window | Vascular / Organ Compartment Measured | Boundary Metric Blindness or Divergence Observed | Dominant Methodological Limits Caught |
| --- | --- | --- | --- | --- |
| [**Machrafi et al. (2026)**](https://doi.org/10.1371/journal.pone.0358954) (`PMC13607996`, `CC BY 4.0`) | Human *in vivo* (`79–98 dGA`, ~11–14 wk, `N = 88` paired) | Placental-loop vs free-loop umbilical vein Doppler velocity | `Vmean,FL > Vmean,PL` in `84/88` (`95.5%`, `+34%`); arterial pulse transmits mechanically into umbilical vein already in 1st trimester | Spreadsheet formula bug `H43 = D43-E36` (`+0.41 cm/s`, flipping `J43` sign); ambiguous enrollment/exclusion wording |
| [**Minns et al. (2026)**](https://doi.org/10.1093/biolre/ioag165) (`PMC13669406`, `CC BY 4.0`) | Ovine *in utero* acute MRI (`120–124 dGA`, `n = 8`) | Umbilical vein, ductus venosus, carotid flow, global vs cerebral `DO2` | Hyperoxia + phenylephrine raised `PaO2`, `SaO2`, and global `fetal DO2` yet lowered carotid flow and `cerebral DO2` while `DV/UV` stayed flat | Acute maternal anesthesia (`pH 7.381 → 7.292`); `n = 7` drops; Lactate `P = 0.0082` vs identical Bonferroni `'a'` |
| [**Baldauf et al. (2026)**](https://doi.org/10.1038/s41390-025-04698-3) (`PMC13672080`, `CC BY 4.0`) | Human *in vivo* MRI (`24–38 wk`) + term placental pathology (`N = 121`) | Total/regional fetal intracranial volume (`ICV`) vs Amsterdam placental malperfusion/hypoplasia | Placental hypoplasia and vascular malperfusion associate with `~20–40 mL` lower fetal ICV; regional deep-structure/ICV ratios rise | **15/33 Table 3 betas drop decimals (`100×` error)**; Discussion inverts `Any pathology` interaction; `100%` single-site controls (`67%` control pathology) |
| [**Çanga et al. (2026)**](https://doi.org/10.3390/diagnostics16142253) (`PMC13409101`, `CC BY 4.0`) | Human *in vivo* ultrasound (`≥32 wk`, `N = 160`: `80` AGA, `80` LO-FGR) | Intrahepatic umbilical–portal venous junction (`T / X / H`) + UA/MCA Doppler + UA pH + `CAPO` | Delivery UA pH (`7.30 vs 7.29`) and LO-FGR UA-PI/MCA-PI/CPR fail to separate `CAPO` while `X-shaped` venous geometry separates (`aOR = 3.341`) | Unblinded sonographer; `1:1` case-control Table 5 base-rate margin fallacy; Table 3 BMI `Q3 = 39.43` outlier; 3 binary MWU footnotes |

**Bottom line:** Across first-trimester umbilical-vein mechanics, third-trimester human hepatic-vs-ductus venous shunting, human fetal brain MRI under placental malperfusion, and ovine hyperoxic redistribution, boundary gas/flow channels systematically miss internal organ-specific redistribution — reinforcing the unpriced `T35` branch-resolved measurement addendum (`measurement-ledger`) while confirming that none of these studies provides individual longitudinal same-unit calibration data or moves any biological/clinical gate (`G1`–`G8`).
