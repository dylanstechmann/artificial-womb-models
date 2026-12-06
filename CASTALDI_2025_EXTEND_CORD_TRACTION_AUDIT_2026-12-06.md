# Castaldi, Davey, Flake et al. (2025, PMC12696492) CHOP EXTEND umbilical-cord-traction audit — plus 2025 OA perfusion screen

**Date:** 2026-12-06  
**Review status:** `candidate` (`human_review: "pending"`, AI-assisted primary-source forensic extraction and bounded metadata screen; no author contacted; [EVIDENCE.md](EVIDENCE.md) unchanged; no biological or clinical gate advances; zero new dimensionless toy physics models per Decision **D24**).

---

## 1. Castaldi, Davey, Flake et al. (2025, `PMC12696492`) — CHOP EXTEND artificial-womb cord-traction audit

- **Citation:** [**Castaldi et al. (2025)**](https://doi.org/10.3389/fmed.2025.1667607), *"Fetal heart and surroundings: umbilical cord traction triggers sympathetic heart rate surge in fetal lambs in the artificial womb,"* *Frontiers in Medicine* (2025-11-04; PMID `41393128`; `PMC12696492`; CHOP EXTEND team including M. G. Davey and A. W. Flake).
- **License & local pinning:** `CC BY 4.0`. Raw NCBI PMC JATS XML (`120,383` bytes, `SHA-256: 1fa8a803415b337f536d7372900ebe285ebeccf31572348d87ecca8eb571ceda`) is verified locally in gitignored `artifacts/castaldi-2025-extend-cord-traction-2026-12-06/` and never redistributed in Git.
- **Extractor & inventory:** [src/wombmodels/castaldi_source.py](src/wombmodels/castaldi_source.py) (`audit-castaldi-source`), [config/source_inventories/castaldi_2025_extend_cord_traction.json](config/source_inventories/castaldi_2025_extend_cord_traction.json), and [tests/test_castaldi_source.py](tests/test_castaldi_source.py).

### Biological relevance for U05 / G3 / T34

In fetal lambs supported on CHOP's **EXTEND** artificial-womb circuit (`29` controlled umbilical-cord-traction experiments across `N = 3` lambs), developmental autonomic maturation sharply splits the hemodynamic response:
- **ANS-mature (`>110 dGA`, 24 trials):** cord traction triggered a heart-rate surge (`172 ± 6 → 215 ± 10 bpm`, `p < 0.001`) and mean arterial circuit pressure rise (`24.0 ± 1.3 → 32.5 ± 2.6 mmHg`), maintaining circuit blood flow (`304 → 309 mL/min`) and oxygen delivery (`28.4 → 29.2 mL/min/kg`).
- **ANS-immature (`<110 dGA`, 5 trials — the extreme-prematurity window):** cord traction elicited **no compensatory FHR surge** (`173 ± 10 → 174 ± 11 bpm`, `p = 0.770`) while **circuit blood flow dropped (`308 ± 8 → 291 ± 4 mL/min`, `p = 0.014`) and oxygen delivery `DO2` dropped (`25.6 ± 0.7 → 23.4 ± 0.3 mL/min/kg`, `p = 0.013`)** — highlighting mechanical umbilical-line handling vulnerability in immature fetuses supported on artificial-placenta circuits.

### Four forensic & statistical catches in Table 1 (`56` literal cells)

| Stratum | Variable (unit) | Beginning | Peak FHR | `t` | `t²` | Printed ANOVA (`(t)`) | `t-test p` | `ANOVA p` | Forensic flag |
| --- | --- | --- | --- | ---: | ---: | ---: | --- | --- | --- |
| ANS-mature (`n=24`) | `FHR` (`bpm`) | `172 ± 6 [149–209]` | `215 ± 10 [167–287]` | `-8.252` | `68.0955` | `47.963` | `<0.001` | `<0.001` | `t² ≠ ANOVA`; non-95%-CI bracket |
| ANS-mature (`n=24`) | `MACP` (`mmHg`) | `24.0 ± 1.3 [16.4–35.4]` | `32.5 ± 2.6 [18.8–46.8]` | `-2.797` | `7.8232` | `7.825` | `0.007` | `0.014` | **Exact 2× `p` mismatch**; non-95%-CI bracket |
| ANS-mature (`n=24`) | `FLOW` (`mL/min`) | `304 ± 3.9 [283–333]` | `309 ± 4.7 [279–336]` | `-1.295` | `1.6770` | `1.677` | `0.216` | `0.216` | non-95%-CI bracket |
| ANS-mature (`n=24`) | `DO2` (`mL/min/kg`) | `28.4 ± 1.2 [19.5–34.8]` | `29.2 ± 1.5 [19.7–37.0]` | `-2.056` | `4.2271` | `4.225` | `0.059` | `0.059` | non-95%-CI bracket |
| ANS-immature (`n=5`) | `FHR` (`bpm`) | `173 ± 10 [139–190]` | `174 ± 11 [134–194]` | `-0.313` | `0.0980` | `0.098` | `0.770` | `0.770` | non-95%-CI bracket |
| ANS-immature (`n=5`) | `MACP` (`mmHg`) | `29.9 ± 5.4 [22.2–51.2]` | `24.5 ± 1.0 [22.0–27.2]` | `0.960` | `0.9216` | `0.921` | `0.392` | `0.392` | non-95%-CI bracket |
| ANS-immature (`n=5`) | `FLOW` (`mL/min`) | `308 ± 8 [290–328]` | `291 ± 4 [278–302]` | `4.208` | `17.7073` | `17.706` | `0.014` | `0.014` | non-95%-CI bracket |
| ANS-immature (`n=5`) | `DO2` (`mL/min/kg`) | `25.6 ± 0.7 [23.4–26.8]` | `23.4 ± 0.3 [22.4–24.0]` | `4.264` | `18.1817` | `18.181` | `0.013` | `0.013` | non-95%-CI bracket |

1. **Severe pseudoreplication (`N = 3` lambs across `29` trials):** Unclustered `t-test` and `ANOVA` treat repeated trials within 3 animals as independent observations (Section 2.3 cites a 1-animal one-sample power calculation).
2. **Asymmetric `[min–max]`-scale intervals mislabeled as `"95% CI"`:** Table 1 Footnote `c` and Results 3.1 call the bracketed intervals `"95% CI"`, yet every interval is strongly asymmetric and spans `~4–9× SEM` around the mean (e.g., `215 ± 10 [167–287]` = `-48/+72 bpm`; `29.9 ± 5.4 [22.2–51.2]` = `-7.7/+21.3 mmHg`), proving they cannot be symmetric `mean ± t·SEM` 95% confidence intervals of the mean.
3. **Exact 2× `t-test` vs `ANOVA` `p`-value mismatch (`MACP`) and `t² ≠ ANOVA` (`FHR`):** For ANS-mature `MACP`, `t² = 7.8232 ≈ F = 7.825` yet `t-test p = 0.007` vs `ANOVA p = 0.014` (one-tailed vs two-tailed mismatch), while all six other rows print identical `p`-values; for ANS-mature `FHR`, `t² = 68.10` vs printed `ANOVA 47.963`.
4. **Misprinted ANOVA column header:** Both Table 1 subheader rows label the ANOVA F-ratio column **`(t)`** instead of **`(F)`**.

---

## 2. Additional 2025 OA *ex vivo* human placental perfusion metadata screen

Structured inventory: [config/source_inventories/ex_vivo_perfusion_2025_oa_screen.json](config/source_inventories/ex_vivo_perfusion_2025_oa_screen.json) (metadata-only; zero XML/supplement downloads).

- [**Bryant et al. (2025-04-15)**](https://doi.org/10.1016/j.jpet.2025.103581) (*JPET*, PMID `40334585`, `PMC12817888`, `CC BY-NC-ND 4.0`): Bidirectional pritelivir transfer across term human placenta with 3 XML tables (patient characteristics, O2/glucose consumption, hCG/lactate production).
- [**Schoenmakers et al. (2025-03-13)**](https://doi.org/10.1002/bcp.70035) (*Br J Clin Pharmacol*, PMID `40083164`, `PMC12304831`, `CC BY-NC 4.0`): Combined *in vivo* (`n = 28`) and *ex vivo* dual-sided human cotyledon betamethasone pharmacokinetics in pre-eclampsia (3 XML tables; Table 3 has 198 cells).

## Reproduction commands

```sh
PYTHONPATH=src python3 -B -m wombmodels audit-castaldi-source \
  --source artifacts/castaldi-2025-extend-cord-traction-2026-12-06/PMC12696492.fullTextXML.xml \
  --out artifacts/castaldi-2025-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/castaldi-2025-audit-2026-12-06 --strict
PYTHONPATH=src python3 -B -m wombmodels validate-observations \
  --dataset artifacts/castaldi-2025-audit-2026-12-06/input_dataset.json \
  --source-root . \
  --out artifacts/castaldi-2025-validated-2026-12-06
```
