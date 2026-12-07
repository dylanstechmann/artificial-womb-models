# Non-EXTEND Artificial-Placenta & G1/G2 Forensic Source Audits (2026-12-07)

**Status:** Candidate AI-assisted offline forensic source audits awaiting independent human review. **Zero** `EVIDENCE.md` promotions, **zero** biological or clinical gate changes (`G1`–`G8` unchanged), **zero** author contact, and **zero** raw XML/XLSX redistribution in Git (all raw `CC BY 4.0` files remain strictly in gitignored `artifacts/`). Personal hobby/learning research synthesis; primary papers and datasets are credited to their respective authors and journals.

---

## 1. Executive summary

Wave 12C extends our forensic audit coverage along two tracks that complement the Wave 9–10 CHOP EXTEND and clinical neonatal audits:

1. **Non-EXTEND artificial-womb / artificial-placenta hardware & hemolysis track (RWTH Aachen group):**
   - **Heyer et al. (2024, *Transplant International*, `PMC11306982`, DOI https://doi.org/10.3389/ti.2024.12947, PMID 39119064, `CC BY 4.0`):** `188` literal table cells across Tables 1–4 (`19` thead + `169` tbody), **10 programmatic forensic catches** via `wombmodels audit-heyer-2024-source`.
   - **Heyer et al. (2025, *Frontiers in Pediatrics*, `PMC12417390`, DOI https://doi.org/10.3389/fped.2025.1616084, PMID 40933703, `CC BY 4.0`):** `33` literal Table 1 cells (`3` thead + `30` tbody) + Eq. 1 MathML + exact stdlib Welch/Student t-test recomputation, **9 programmatic forensic catches** via `wombmodels audit-heyer-2025-source`.
2. **G1/G2 early human embryogenesis & bioprinted placental-organoid track:**
   - **Bower et al. (2026, *Nature*, `PMC13716833`, DOI https://doi.org/10.1038/s41586-026-10792-1, PMID 42350792, `CC BY 4.0`):** `MOESM9` (`178` cells, Fig. 1e–j) + `MOESM10` (`17,959` cells, Fig. 2a/b/d/e) + `MOESM16` (`111` cells, Ext. Data Fig. 4c/e; `5.7 MB` `MOESM12` intentionally excluded), **8 programmatic forensic catches** via `wombmodels audit-nanog-embryo-source`.
   - **Richards et al. (2025, *Nature Communications*, `PMC12432263`, DOI https://doi.org/10.1038/s41467-025-62996-0, PMID 40940337, `CC BY 4.0`):** `MOESM8` (`1,442` populated cells across `29` sheets), **8 programmatic forensic catches** via `wombmodels audit-bioprinted-trophoblast-source`.

| Study | Journal / Year | DOI / PMCID | Audited scope | Catches | Audit module / CLI | Inventory JSON |
| --- | --- | --- | --- | --- | --- | --- |
| Heyer et al. | *Transpl Int* 2024 | https://doi.org/10.3389/ti.2024.12947 / `PMC11306982` | 188 cells (Tables 1–4) | 10 | `heyer_2024_source.py` / `audit-heyer-2024-source` | `config/source_inventories/heyer_2024_artificial_womb_chamber.json` |
| Heyer et al. | *Front Pediatr* 2025 | https://doi.org/10.3389/fped.2025.1616084 / `PMC12417390` | 33 cells (Table 1) + Eq. 1 | 9 | `heyer_2025_source.py` / `audit-heyer-2025-source` | `config/source_inventories/heyer_2025_shear_hemolysis.json` |
| Bower et al. | *Nature* 2026 | https://doi.org/10.1038/s41586-026-10792-1 / `PMC13716833` | `MOESM9` (178) + `MOESM10` (17,959) + `MOESM16` (111) | 8 | `nanog_embryo_source.py` / `audit-nanog-embryo-source` | `config/source_inventories/nanog_2026_human_embryo_epiblast.json` |
| Richards et al. | *Nat Commun* 2025 | https://doi.org/10.1038/s41467-025-62996-0 / `PMC12432263` | `MOESM8` (1,442 cells, 29 sheets) | 8 | `bioprinted_trophoblast_source.py` / `audit-bioprinted-trophoblast-source` | `config/source_inventories/bioprinted_2025_trophoblast_organoids.json` |

---

## 2. Heyer et al. (2024, `PMC11306982`): RWTH Aachen Volume-Adjustable Liquid Filled Chamber (LFC)

- **Citation:** Heyer J, Schubert F, Seitz AL, Steinle Y, Arens J, Orlikowsky T, Steinseifer U, Schmitz-Rode T, Jansen SV, Schoberer M. *A Volume-Adjustable Artificial Womb for Extremely Preterm Infants.* *Transplant International*. 2024;37:12947. DOI: https://doi.org/10.3389/ti.2024.12947 | PMID: 39119064 | PMCID: `PMC11306982` (`CC BY 4.0`).
- **Pinned local artifact (untracked):** `artifacts/heyer-2024-artificial-womb-chamber-2026-12-07/PMC11306982.fullTextXML.xml` (`84,913` B, SHA-256 `e0947ada446f7f7c01e74ba5426adf0eb8e4935676d3e6d78e0065fb01c16fb5`).
- **Extracted cells:** `188` literal cells (`Table 1`: `4+45=49`, `Table 2`: `4+28=32`, `Table 3`: `3+27=30`, `Table 4`: `8+69=77`).

### Verified forensic catches (10)
1. **Table 2 CRL inversion (`233 → 232 mm`):** Crown-to-rump length drops from `233 (17)` mm at GA 25 wk to `232 (18)` mm at GA 26 wk (`-1 mm` non-monotonic inversion inside `[195, 204, 213, 233, 232, 242, 250]`).
2. **Expanded AAS volume contradiction (`7.0` vs `6.8 L`):** Abstract claims `"variable between 3.6 and 7.0 L"` and Results reports `3.6 L` inner + `3.4 L` removed sizing fluid (`= 7.0 L`, leaving `0.2 L` of `3.6 L` interspace inside the `7.2 L` outer sac), whereas Figure 2 caption reports `"from 3.6 L ... to 6.8 L"` (`-0.2 L`).
3. **Filtration volume contradiction (`10.0` vs `6.2 L`):** Table 3 `R11` states `800 mL/min` filters the entire fluid in `12.5 min` (implying `10.0 L`), whereas Discussion cites a `6.2 L` UV-irradiated reservoir (`7.75 min` mean passage time; geometric PMMA box `135 × 580 × 176 mm = 13.78 L`).
4. **UV-C thermal shutoff `1.94×` bypass & CSTR short-circuiting:** Results states the UV-C lamp switches off `"for 15 min every 30 min to prevent overheating"`. At `800 mL/min`, `12.0 L` (`12.0 / 6.2 = 1.9355× ≈ 1.94×` of the entire `6.2 L` reservoir) passes completely unirradiated during every shutoff. Even while ON, extrapolating a static `50 mL` tube (`n = 2` vs `1` control, `5 min`) to a continuous `6.2 L` reservoir (`τ = 7.75 min`) neglects mixed-vessel residence-time short-circuiting (`1 - exp(-5/7.75) = 47.5%` exiting in `< 5 min`).
5. **`EMPIGEN BB` dialyzer side swap & detergent mismatch:** Methods puts `EMPIGEN BB Detergent` (`271.44 Da`, zwitterionic betaine detergent — `2.71×` smaller than DPPC `735 Da`, not a phospholipid) on the **AAS side** and `3-(N,N-Dimethylmyristylammonio)-propanesulfonate` (`391.65 Da`, zwitterionic sulfobetaine detergent) on the **filtration side**, whereas Results puts `EMPIGEN BB` on the **dialysate side**. Sampling is also stated as `0–360 min` for a `240 min` run.
6. **Table 4 malformed cell & Fig. 1 caption defect:** Table 4 Day 3 `ppadding` literally prints `"27.03 (0.40"` (unclosed parenthesis), and Fig. 1 caption duplicates `(D)` while omitting `(C)`.
7. **Table 4 7-day drift vs Abstract claim:** Despite Abstract `"36.8°C ± 0.3°C without pressure loss over 7 days"`, `Tinner` drops `-0.71°C` (`37.37 → 36.66°C`), `Touter` drops `-1.94°C` (`39.24 → 37.30°C`), `ppadding` drops `-1.29 mmHg`, `pinner_in` drops `-1.49 mmHg`, `pinner_out` drops `-0.46 mmHg`, and `ε inner` jumps `8×` on Day 2 (`0.003 → 0.024`) without spectrophotometer calibration limits.
8. **Table 3 `R1` normal-coverage error & typo:** Prints `"plus two standard deviations to allow 95.5% of neonates to fit into the ASS"` (`ASS` typo for `AAS`; one-sided `<= mean + 2 SD` is `97.72%`, not two-sided `95.45%`; Discussion later claims `90%`).
9. **Ten editorial/vendor typos in XML:** `Anmion Flush`, `Brenburg`, `R7R8`, `microorganissms`, `Omgea`, `Rodan, Denmark`, `271.44 DA`, `735 DA`, `Marquet, Raststatt`, `Patridge et al.`.
10. **Non-biological benchtop scope:** 3D-printed TU/e fetal MRI manikins, dyed water surrogate, silicone umbilical dummy, and static `n = 2` UV smear samples; zero animal or clinical tests.

---

## 3. Heyer et al. (2025, `PMC12417390`): Neonatal vs Porcine In-Vitro Blood-Pump Hemolysis

- **Citation:** Heyer J, Volmering S, Hoyos-Banchon C, Koc S, Jeremiah L, Steinseifer U, Orlikowsky T, Jansen SV, Clauser JC, Schoberer M. *In vitro investigation of elevated hemolysis susceptibility in neonatal blood.* *Frontiers in Pediatrics*. 2025;13:1616084. DOI: https://doi.org/10.3389/fped.2025.1616084 | PMID: 40933703 | PMCID: `PMC12417390` (`CC BY 4.0`).
- **Pinned local artifact (untracked):** `artifacts/heyer-2025-shear-hemolysis-2026-12-07/PMC12417390.fullTextXML.xml` (`78,177` B, SHA-256 `573306fbe20a00eda0c106c6e17413c8d81c80a2e9ec3c8cf0f5311dc4030d66`).
- **Extracted cells:** `33` literal Table 1 cells (`3` thead + `30` tbody) plus Eq. 1 MathML and Results summary statistics.

### Verified forensic catches (9)
1. **One-tailed vs two-tailed t-test significance collapse:** Recomputing exact tests from published neonatal NIH (`0.165 ± 0.082`, `n = 9`) vs porcine NIH (`0.101 ± 0.038`, `n = 7`) yields:
   - **Welch:** `t = 2.07273`, `df = 11.8256`, **1-tailed `p = 0.03037`**, **2-tailed `p = 0.06073`**.
   - **Student:** `t = 1.90137`, `df = 14`, **1-tailed `p = 0.03902`**, **2-tailed `p = 0.07804`**.
   Neither two-tailed test reaches `p < 0.05` despite a two-sided equality null (`H0: equal NIH in the mean`); published `p = 0.03` matches ONLY the one-tailed Welch p-value.
2. **Contradictory porcine exclusion accounts & equal-n wording:** Results paragraph 1 attributes both porcine exclusions (`2/9`) to non-linear free hemoglobin increase, while paragraph 2 attributes 1 to static-reference non-linearity and 1 to insufficient circuit mixing (`"measurement failure at 240 min−1"`). Methods claims equal donor experiment counts despite `10` neonatal vs `9` porcine initiated (`9` vs `7` analyzed).
3. **Equation 1 denominator `× 1000` unit typo:** Printed MathML places `· 1000` in the denominator (`NIH = [ΔfHB · V · (100 - Hct)/100] / [Q · ΔT · 1000] [g/100 L]`), off by `1,000×` for the paper's own units (`mg/dL`, `mL`, `mL/min`, `min`, where `1 mg/dL = 1 g/100 L` and omitting `/ 1000` reproduces neonatal `0.1660` vs `0.165` and porcine `0.1013` vs `0.101 g/100 L`).
4. **Uncompensated `9.1%` blood-draw volume depletion:** Five `1 mL` blood draws (`0, 60, 90, 120, 240 min`) remove `5 mL` from a `55 mL` priming volume (`5 / 55 = 9.091% ≈ 9.1%`) without replacement while Eq. 1 holds `V = 55 mL` constant.
5. **Unequal circuit averaging & static-reference shortfall:** Table 1 shows only `3/9` neonatal experiments averaged 2 parallel circuits (`6/9` ran 1) and only `6/9` had a static reference (`#3, #8, #9 = No`), whereas porcine always averaged 2 circuits + 1 static reference per donor, mechanically shrinking porcine variance and confounding the claimed `2×` wider neonatal donor SD.
6. **Collection & additive asymmetry:** Porcine slaughterhouse blood received heparin + gentamicin (`1.6 mL/L`) + 50% glucose (`1.8 mL/L`) + `100 mL/L` saline, while term C-section neonatal blood (hand-pressed from cords/placentas, pooled or separate) received heparin only.
7. **Biological & standard citation errors:** Introduction states `"neonatal red blood cells have a nucleus"` (circulating neonatal RBCs are enucleated; nucleated RBCs are a minor subpopulation) and cites nonexistent `"ASTM 1843"` vs `"ASTM 1841-19"` in Methods.
8. **Pressure-drop contradiction & typos:** Methods states `"110 mmHg ± 10 mmHg"` then `"100 mmHg"` in the next sentence; also contains `"Medos, Stadt, Germany"` (untranslated German placeholder for Stolberg), `"0.9 NaCL"`, `"g 100l−1"`, and `"240 min−1"`.
9. **Term-cesarean off-label pump scope mismatch:** Term cesarean cord/placental blood tested at an off-label low-flow/high-pressure DP3 pump point (`70 mL/min`, `110 mmHg`) rather than 24-wk EPI blood or pumpless AP circuits; zero individual run values published.

---

## 4. Bower et al. (2026, *Nature*, `PMC13716833`): Human NANOG Base Editing (G1 Context)

- **Citation:** Bower OJ, R. Orsi AE, McMahon R, Staneva D, Blagrove JR, Singh K, Simon CS, McCarthy A, Garcia P, Shaikly V, Taranissi M, Wilding M, Serhal P, Odia RA, Vasilic M, Choudhary M, Papathanasiou A, Elder K, Snell P, Christie L, Arbab M, Liu DR, Herbert M, Harasimov K, Niakan KK. *Base editing reveals an essential role for NANOG in human embryogenesis.* *Nature*. 2026;658:1281–1288. DOI: https://doi.org/10.1038/s41586-026-10792-1 | PMID: 42350792 | PMCID: `PMC13716833` (`CC BY 4.0`).
- **Pinned local artifacts (untracked; `5.7 MB` `MOESM12` intentionally excluded):**
  - `PMC13716833.fullTextXML.xml` (`216,969` B, SHA-256 `324e3c6fd810b938767f65bab0052a4554489a1d3369d317ad5ffd2f7dc6dae5`)
  - `41586_2026_10792_MOESM9_ESM.xlsx` (`21,589` B, SHA-256 `12696345b0a50a61d89f2229033775f71724d64bd491efd18b249b765537238b`, `178` populated cells)
  - `41586_2026_10792_MOESM10_ESM.xlsx` (`135,123` B, SHA-256 `4227f8cbd27e01ea50d6f5f5d5f597c844422e81f1a64f960fa5fb5dc37adb7f`, `17,959` populated cells)
  - `41586_2026_10792_MOESM16_ESM.xlsx` (`22,052` B, SHA-256 `3169ddfb966232b3d531b565a4d2f3f4f3dea1e58b39b5a9ca922d4a786b0562`, `111` populated cells)

### Verified forensic catches (8)
1. **All 5 Fig. 1e–i count panels fail `p < 0.05`:** Across `n = 8` Control vs `n = 7` NANOG-targeted blastocysts in `MOESM9`, every cell-count panel is non-significant under BOTH Welch and Student two-tailed t-tests: Total (`W p = 0.3723`), GATA3+ (`W p = 0.4136`), ICM (`W p = 0.2230`), **NANOG+ (`W p = 0.06566 ≈ 0.0657`, `S p = 0.06848`)**, and GATA4+ (`W p = 0.5650`).
2. **`Control #5` `0/0 → 0%/0%` percentage distortion (`6.2×` / `2.6×`):** Control Embryo #5 has `0` ICM cells (`0` NANOG+, `0` GATA4+), yet `MOESM9 Fig. 1j` encodes `0/0` as `0%` NANOG+ and `0%` GATA4+ (sum `0%`). Including this undefined `0/0` row shifts `% NANOG+` Welch `p` from `0.00354` to `0.02187` (**`6.18× ≈ 6.2×`**) and shifts `% GATA4+` Welch `p` in the opposite direction from `0.00354` to `0.00134` (**`2.64× ≈ 2.6×`**).
3. **Methods vs Fig. 1 statistical & anatomical contradictions:** Methods states unpaired two-tailed Student's t-test and `mean ± s.d.`, directly contradicting Fig. 1e–i caption's two-tailed Welch's t-test and `mean ± s.e.m.`; Fig. 1e–i caption also mislabels panel `(i)` as `"primitive ectoderm"` instead of `"primitive endoderm"`.
4. **Extended Data Fig. 3i vs 4c misnumbering & duplicate off-target sheets:** Main text cites `Extended Data Fig. 3i` (inside a mouse-zygote figure) for the `10/16 = 62.5%` arrested human embryo editing chart whose Source Data lives in `MOESM16` under comma-typo sheet `"Extended Fig, 4c"`; `MOESM16` `"Extended Fig, 4e"` verbatim duplicates all 10 off-target loci from `MOESM10` `"Fig. 2d"` (formulas only on row 1, hardcoded numbers on rows 2–10).
5. **Unassigned DAPI nuclei:** `13/15` embryos have `Total > GATA3+ + ICM` (`58` unassigned nuclei: `24/1295 = 1.85%` Control, `34/965 = 3.52%` NANOG-targeted, up to `15/103 = 14.6%` in NANOG #7), while `ICM == NANOG+ + GATA4+` holds across all `15/15` embryos.
6. **Blastocyst mosaicism & scRNA-seq attrition:** `MOESM10 Fig 2a, 2b` records `46` biopsies across `12` blastocysts (`17` Hom `37.0%`, `22` Het/Mosaic `47.8%`, `7` WT `15.2%`); only `3/12` blastocysts (`#4, #7, #8`) are uniformly homozygous across biopsies, Blastocyst `#12` lysed (`0` cells), and internal `AAVS1` controls comprise only `42` cells from `2` embryos.
7. **Fig. 2e bulk RNA-seq off-target mean deltas:** Recomputing all `1,772` raw loci matches the embedded summary table exactly (`A>G` `+1.31%` vs text `1.2%`; `C>G` `+1.99%` vs text `1.6%`; `T>C` `+1.23%`), with treated-only locus counts rising `+19.3%` (`A>G`) and `+59.3%` (`C>G`) in hESCs.
8. **G1 preimplantation scope only:** Day-6 human blastocyst base-editing study; no post-implantation culture or clinical claim; `0` biological gate movement.

---

## 5. Richards et al. (2025, *Nature Communications*, `PMC12432263`): Bioprinted Trophoblast Organoids (G2 Context)

- **Citation:** Richards C, Chen H, O'Rourke M, Bannister A, Owen G, Volkerling A, Ghosh A, Gorrie CA, Gallego-Ortega D, Bottomley AL, Padula MP, McGrath KC, Cole L, Hansbro PM, McClements L. *Matrix directs trophoblast differentiation in a bioprinted organoid model of early placental development.* *Nature Communications*. 2025;16:8267. DOI: https://doi.org/10.1038/s41467-025-62996-0 | PMID: 40940337 | PMCID: `PMC12432263` (`CC BY 4.0`).
- **Pinned local artifacts (untracked):**
  - `PMC12432263.fullTextXML.xml` (`214,395` B, SHA-256 `7e9cbb7f348dbf4e883fa64b49482ff5f43e5d4b5d3ce446d7239410a9bb4c49`)
  - `41467_2025_62996_MOESM8_ESM.xlsx` (`47,087` B, SHA-256 `55bbea55a7bf921bac2dce8ccd908f4c13688df0a8180ef933ededa1d4fd2046`, `1,442` populated cells across `29` sheets)

### Verified forensic catches (8)
1. **Hard `Fig. 4d` vs `Fig. 4e` Metformin mismatch (`0.8025` vs `0.6765`, `-15.7%`):** Across all 18 Day 12 normalized Alamar Blue rows paired between `Figure 4d` (`D2:D19`) and `Figure 4e` (`B2:B19`), 17 match bit-for-bit while row 19 (`Metformin` rep 3) prints `0.802484` in `Figure 4d` vs `0.676458` in `Figure 4e` (`-0.126026` / `-15.70%`), shifting the Metformin Day 12 mean from `0.8087` to `0.7667` (`-5.2%`).
2. **`11` `log2(5000)` LOD floor zero-variance cells in `Fig. 3d`:** Proteomics `Figure 3d` contains 11 exact `log2(5000) = 12.28771238` imputed floor cells (`SCD` Matrigel `3/3`, `HLA-G` Matrigel `3/3`, `SYCY2` Matrigel `2/3`, `SYCY2` Bioprint `3/3`), causing zero-variance Student's t-tests (`SCD p = 0.0033`, `HLA-G p < 0.0001`).
3. **`Fig. 1f` vs `Supp. Fig. 1g` `-1` offsets & Day 1 zeros:** Bioprint Day 11 Alamar Blue reps 2 and 3 drop by `-1` each (`2409 → 2408`, `2811 → 2810`) between `Figure 1f` and `Supplementary Figure 1g` row 5 (Matrigel matches), and `Supplementary Figure 1g` Day 1 Matrigel records two zero replicates (`78.75, 0, 0`).
4. **`n = 1` panels & cross-figure reuse:** `Figure 2a`, `Figure 4f`, and `Supplementary Figure 3e` each have `n = 1` per condition, and Control / `20 ng/mL TNFa` replicates from `Fig. 4b/4c/4d/4f` are reused verbatim in `Supp. Fig. 3a/3b/3d/3e`.
5. **ACH-3P choriocarcinoma hybrid vs primary `CT29` TSC gap:** Figs. 1–5 use immortalized male ACH-3P (12-wk primary trophoblast × AC1-1 choriocarcinoma, requiring azaserine/hypoxanthine selection); primary-like male `CT29` Okae TSCs (Fig. 6) are growth-restricted in blank 1.1 kPa PEG (`Fig. 6d` formation metric `14.80` vs Matrigel `43.35`) and require peptide-rich PEG.
6. **Inverted Fig. 6d efficiency formula & uneven Fig. 6e column counts:** Fig. 6d caption defines efficiency as `"number of cells seeded per unit/number of organoids"` (inverted ratio), and Fig. 6e Matrigel Size has uneven counts (`TOM 14`, `STB-DM 17`, `EVT-DM 29`) vs `n = 10/group` in Count.
7. **Fig. 1d viability drop & editorial defects:** Bioprinted ACH-3P viability (`48.00 ± 7.2%`) is nearly half of Matrigel (`92.93 ± 1.9%`, `p = 0.0038` vs Results `p = 0.004`); XML/workbook contain `"1.238 proteins"`, `"****p < 0.001"`, `"p*<0.05"`, `"media ± IQR"`, and trailing-space sheet name `"Figure 2l "`.
8. **G2 avascular organoid scope only:** No maternal-fetal perfusion, no embryo proper, male lines only; `0` biological or clinical gate changes.

---

## 6. Cross-track governance synthesis & limits

- **Zero biological or clinical gate advancement:** None of these four papers advances `G1`–`G8` or supplies human clinical readiness or physiological model calibration.
- **Zero `EVIDENCE.md` promotion without human review:** All four studies remain `review_status: "candidate"`, `human_review: "pending"`, `evidence_md_promoted: false`, tracked in `config/source_inventories/` and queued for human review alongside the Wave 9–10 candidate audits in [UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md).
- **Non-redistribution & reproducibility:** All eight raw `CC BY 4.0` files reside solely in gitignored `artifacts/` and are SHA-256-pinned inside each audit module and inventory JSON. Every CLI rejects missing, symlinked, or tampered files fail-closed before creating output directories, and every published bundle passes `wombmodels verify-bundle --strict` after relocation.
