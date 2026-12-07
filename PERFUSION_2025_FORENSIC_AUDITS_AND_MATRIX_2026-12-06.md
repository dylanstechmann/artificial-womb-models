# 2025 Ex-Vivo Human Placental Perfusion Forensic Audits & 6-Study Comparability Matrix (2026-12-06)

**Status:** AI-assisted offline forensic source audit (candidate only; `human_review: "pending"`). Not promoted into [EVIDENCE.md](EVIDENCE.md); no pharmacokinetic/transport model fit, biological capability claim, or gate movement (`G1`–`G8`).  
**Non-redistribution:** Both raw NCBI PMC JATS XML files (`PMC12304831` `CC BY-NC 4.0`, `PMC12817888` `CC BY-NC-ND 4.0`) remain strictly in gitignored local `artifacts/` and are verified offline by exact byte length and SHA-256 via `wombmodels audit-schoenmakers-source` and `wombmodels audit-bryant-source`.

---

## 1. Schoenmakers et al. (2025, `PMC12304831`) — Betamethasone In-Vivo PK & Ex-Vivo Cotyledon Perfusion

- **Citation:** [**Schoenmakers et al. (2025-03-13)**](https://doi.org/10.1002/bcp.70035), *British Journal of Clinical Pharmacology*, PMID `40083164`, `PMC12304831` (`CC BY-NC 4.0`).
- **Pinned local artifact:** `artifacts/schoenmakers-2025-betamethasone-perfusion-2026-12-06/PMC12304831.fullTextXML.xml` (`138,713` bytes; `SHA-256: d18261cbcbc95359b7cde182c41bda8c838ca5f72147bb87e1147f170429c65d`).
- **Automated extractor:** [schoenmakers_source.py](src/wombmodels/schoenmakers_source.py) (`wombmodels audit-schoenmakers-source`), extracting all **354 literal tbody cells** across Table 1 (`14 × 4 = 56`), Table 2 (`10 × 10 = 100`), and Table 3 (`22 × 9 = 198`), emitting `16` Table 3 placenta observations (`Placentas 1–8`, preserving explicit `"missing"` disc weight on Placenta 8) and `2` complete `cohort_coverage` blocks (`30 → 28 + 2` in-vivo PK; `5 → 3 + 2` ex-vivo perfusion).

### Programmatic forensic catches (`schoenmakers_forensic_checks.csv`)
1. **Hard double arithmetic & range contradiction in Table 1 (`Distribution of BMI, n (%)`):**
   - Total cohort (`n = 28`) splits into `No pre-eclampsia (n = 23)` and `Early-onset pre-eclampsia (n = 5)`.
   - Row `25–30 kg/m² (n = 9)` prints Total `9 (32%)`, No-PE `6 (26%)`, Early-onset PE `2 (40%)` → **`6 + 2 = 8 ≠ 9`** (short by 1).
   - Row `≥40 kg/m² (n = 2)` prints Total `2 (7%)`, No-PE `2 (9%)`, Early-onset PE `1 (20%)` → **`2 + 1 = 3 ≠ 2`** (excess by 1).
   - Crucially, Early-onset PE's own printed continuous BMI row in Table 1 is **`26.8 (23.7–35.3)`** (maximum = **`35.3 kg/m²`**). Having `0` patients in `31–39 kg/m²` and `1 (20%)` patient in `≥40 kg/m²` is **mathematically impossible** against the printed maximum of `35.3 kg/m²` (which must fall in `31–39 kg/m²` and cannot exceed `40 kg/m²`).
2. **Complete clinical confounding of ex-vivo perfusion vs explants/qPCR (Table 3):**
   - Only `3/8` placentas (`#1, #2, #3`) underwent ex-vivo dual-sided cotyledon perfusion (`Yes, Yes, Yes`), and **all three are normotensive term male controls (`39+0`, `39+0`, `39+3` weeks; `0` betamethasone doses)**.
   - **Zero (`0/4`) early-onset pre-eclampsia placentas (`#4–#7`, all female, preterm `24+0`–`29+4` weeks, betamethasone-exposed)** underwent ex-vivo perfusion (`No, No, No, No`); they were studied only via placental explants and qPCR.
   - Placenta `#8` (`Control`, `39+4`, `Female`, non-perfused) literally prints `"missing"` for `Placental disc weight (g)`.
3. **40% ex-vivo perfusion exclusion omitted from Table 3 + in-vivo disposition:**
   - Results reports `3/5` (`60%`) ex-vivo dual-sided cotyledon perfusions passed QC (antipyrine F/M `0.99 ± 0.01`, 40-kDa FITC-dextran M/F `0.0053 ± 0.0008`), leaving `2/5` (`40%`) excluded with no clinical rows or failure causes in Table 3.
   - In vivo, `30` patients enrolled and `2` withdrew (`n = 28`), and `8/202` (`4.0%`) serum samples were excluded leaving `194` (`162 + 32 = 194`, reconciling in Table 1).
4. **Ineligibility for dimensional transport fitting:** No raw per-placenta perfusion concentrations over the 8 timepoints (`3 h`), reservoir volumes, sample-removal volumes, cotyledon weights, or mass-balance recoveries are tabulated in the JATS XML.

---

## 2. Bryant et al. (2025, `PMC12817888`) — Pritelivir Bidirectional Term Human Placental Perfusion

- **Citation:** [**Bryant et al. (2025-04-15)**](https://doi.org/10.1016/j.jpet.2025.103581), *Journal of Pharmacology and Experimental Therapeutics*, PMID `40334585`, `PMC12817888` (`CC BY-NC-ND 4.0`).
- **Pinned local artifact:** `artifacts/bryant-2025-pritelivir-perfusion-2026-12-06/PMC12817888.fullTextXML.xml` (`126,555` bytes; `SHA-256: f3b4f1fb6d05b0018be69ebf1034c23662abbd4a5d04354ba8a679d4a93dde7c`).
- **Automated extractor:** [bryant_source.py](src/wombmodels/bryant_source.py) (`wombmodels audit-bryant-source`), extracting all **198 literal tbody cells** across Table 1 (`17 × 4 = 68`), Table 2 (`5 × 13 = 65`), and Table 3 (`5 × 13 = 65`), emitting `75` `mean_sd` summary observations across `Pre-exp`, `60`, `120`, `180`, and `240 min` plus `1` complete `31 → 28 + 3` `cohort_coverage` block.

### Programmatic forensic catches (`bryant_forensic_checks.csv`)
1. **Denominator cascade across Table 1, Results, Table 2, and Table 3:**
   - Table 1 headers list **pre-exclusion** counts: `Control M-to-F (n = 10)`, `PRV M-to-F (n = 11)`, `PRV F-to-M (n = 10)` (`31` placentas total).
   - Methods/Data analysis excludes `2` M-to-F and `1` F-to-M experiments for QC failure (`fetal arterial pressure >= 50 mmHg`, `fetal volume loss > 2 mL/h`, or `fetal v-a pO2 < 60 mmHg`), leaving `n = 9` in each PRV arm (`28` retained).
   - Table 2 footnote reports `mean ± SD of 9–10 placentas`, whereas **Table 3 footnote drops to `8–10 placentas` without identifying which group or timepoint lost at least one additional placenta**.
2. **Triple α-1-acid glycoprotein (AAG) sample-size contradiction:**
   - Methods states AAG was added in **`n = 3` M-to-F** and **`n = 2` F-to-M** runs.
   - Data analysis states AAG had no influence in **`n = 1` M-to-F** and **`n = 2` F-to-M** runs.
   - Results non-AAG `CLindex` subgroup analysis reports **`n = 7` M-to-F** and **`n = 8` F-to-M** (out of `n = 9` retained per arm, implying **`n = 2` M-to-F** and **`n = 1` F-to-M** with AAG).
   - Zero pairs among the three stated counts (`3/2`, `1/2`, `2/1`) agree.
3. **Editorial defects verified verbatim in XML:**
   - **Swapped Table 2 footnotes `b` and `c`:** Table 2 marks `Control^b` and `Pre-exp^c`, yet footnote `b` defines the pre-experimental period and footnote `c` defines Control placentas (reversed relative to Table 2 headers and Table 3).
   - **Fig. 5 caption paste corruption:** The Fig. 5 BeWo/HUVEC cell-viability caption contains an accidentally pasted sentence fragment from Table 2 Footnote `a` (*"for glucose consumption obtained during the experimental period..."*).
   - **Unit typo in Results:** Tissue retention prints `"15.2% ± 5 μg/g tissue"` (spurious `%` on a `μg/g` concentration).
4. **Empirical acute 4-hour ex-vivo human placental viability decay & tissue sequestration (U01/U02 + `collection-accounting`):**
   - Even untreated **Control** term human cotyledons (`n = 10`, 60-min wash + 30-min baseline + 240-min closed-closed recirculation) exhibit statistically significant declines by `240 min` across **glucose consumption** (`0.30 ± 0.10 → 0.24 ± 0.09* μmol/g/min`, `84 ± 7%*`), **free β-hCG release** (`48 ± 36 → 34 ± 29* mIU/min`, `85 ± 5%*`), and **lactate production** (`0.30 ± 0.08 → 0.27 ± 0.07* μmol/g/min`, `84 ± 4%*`), which the Discussion explicitly attributes to the time ceiling of current ex-vivo lobule support.
   - On Control `240 min` β-hCG, the ratio of group means (`34 / 48 = 70.8%`) diverges by **`14.2 percentage points`** from the printed mean of per-placenta ratios (`85 ± 5%`), illustrating why group-mean ratios cannot replace individual placenta trajectories.
   - At `240 min` M-to-F perfusion, `44% ± 5%` remains maternal and `20% ± 2%` crosses to fetal, leaving **`36% ± 5%` sequestered in placental tissue** (`30% ± 7%` F-to-M; `115% ± 23%` direct homogenate recovery), directly instantiating the tissue-sink ambiguity modeled in `collection-accounting`.

---

## 3. Six-Study Ex-Vivo Human Placental Perfusion Comparability Matrix (2020–2026)

All six audited peer-reviewed human ex-vivo dual-sided placental perfusion studies remain **ineligible for dimensional transport-parameter fitting** under [PERFUSION_COMPARABILITY_INTAKE_2026-10-10.md](PERFUSION_COMPARABILITY_INTAKE_2026-10-10.md) and **U01/U02**:

| Study (DOI / PMCID) | Duration & configuration | Starting / retained disposition | Individual trajectories? | Per-run volume / removal / recovery? | Key forensic / physiological boundary |
| --- | --- | --- | --- | --- | --- |
| [**Mathiesen et al. (2020)**](https://doi.org/10.1371/journal.pone.0233979) (*PLOS ONE*) | Term; closed-closed (`6 h`, 5 analytes) | Separate S1 selection funnel vs 22-run workbook (unreconciled key) | Yes (concentrations) | Missing per-sample removal & end-volume ledger | Strongest concentration dataset audited, but missing volumes/recovery block mass-balance fit. |
| [**Eliesen et al. (2024)**](https://doi.org/10.1016/j.crtox.2024.100149) (*Current Research in Toxicology*) | Term; closed-closed (`3 h`, tofacitinib/AP) | `n = 3` placentas (Table S3) | Yes (70 cells, 3 placentas) | Missing per-run volume/removal/recovery join | Table S3 fetal `180 min` derives to `25.0 ± 5.0 nM` vs `24.8 ± 4.7 nM` printed in Results. |
| [**Schoenmakers et al. (2025)**](https://doi.org/10.1002/bcp.70035) (`PMC12304831`) | Term controls only (`3 h`, betamethasone) | `5` attempted → `3` passed QC (`60%`), `2` omitted from Table 3; `0/4` eoPE perfused | No (clinical Table 3 only; curves in Fig. S6) | Missing | Table 1 BMI row-sum (`6+2=8≠9`, `2+1=3≠2`) & range (`max 35.3` vs `≥40`) contradiction; `0/4` eoPE perfused. |
| [**Bryant et al. (2025)**](https://doi.org/10.1016/j.jpet.2025.103581) (`PMC12817888`) | Term; closed-closed (`4 h`, pritelivir/AP) | `31` Table 1 → `28` post-QC (`3` excluded); Table 3 drops to `n = 8–10` | No (group means in Tables 2–3; curves in Figs. 2–3) | Nominal `250/150 mL` starting volumes; no per-run removal ledger | Control 4-hour metabolic/endocrine decline (`-15%` to `-16%`); `30–36%` tissue sequestration; triple AAG `n` contradiction; swapped Table 2 footnotes `b`/`c`. |
| [**Ollivier et al. (2026)**](https://doi.org/10.1111/1471-0528.70168) (`PMC13040426`) | Term; closed-closed (`3 h`, aciclovir/AP) | `n = 9` retained (Table S1) | Endpoint ratios only (44 cells) | Missing per-placenta `Vf/Vm` (`0.328–1.333` implied) | Results-vs-Table-S1 antipyrine FTR/ratio swap (`81%` vs `39%`); substituting group volumes yields up to `18.29 pp` error. |
| [**Loza et al. (2026)**](https://doi.org/10.1002/pmf2.70363) (`PMC13505339`) | Term; closed-closed (`3 h`, onabotulinumtoxinA) | Complete `7 → 5 + 2` (`28.6%` pre-perfusion exclusion) | Table 1 pH/pressure only (30 cells) | Missing volumes, cotyledon weights & antipyrine table | Maternal analyte sampling in `Trials 4–5` only (`n = 2/5`); 3 missing fetal timepoints in Fig. 3; unexplained Trial 2 antipyrine drop. |

**Combined conclusion (candidate, human review pending):** Across all six 2020–2026 human ex-vivo placental perfusion studies, (1) perfusion duration remains capped at `3–6 hours` with statistically significant baseline metabolic/endocrine decline already evident at `4 hours` in untreated term controls (Bryant 2025), (2) pre-perfusion/QC attrition reaches `28.6%–40%` where fully disclosed (Loza 2026, Schoenmakers 2025), (3) substantial non-linear tissue sequestration (`30–36%` for pritelivir) confounds two-compartment concentration-only models, and (4) none of the six public files supplies a complete per-run volume, sample-removal, concentration, and recovery ledger needed for dimensional mass-balance fitting.
