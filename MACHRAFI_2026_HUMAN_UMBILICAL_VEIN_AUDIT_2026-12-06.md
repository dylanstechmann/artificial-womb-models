# Machrafi et al. (2026, PMC13607996 / S4.xlsx) first-trimester human umbilical-vein Doppler audit — plus late-2026 umbilical/AP hardware addendum

**Date:** 2026-12-06
**Review status:** `candidate` (`human_review: "pending"`, AI-assisted forensic extraction and bounded metadata screen; no author contacted; [EVIDENCE.md](EVIDENCE.md) unchanged; no biological or clinical gate advances).

---

## 1. Machrafi et al. (2026) primary-source forensic audit (`PMC13607996` + `S4.xlsx`)

- **Citation:** [Machrafi et al. (2026)](https://doi.org/10.1371/journal.pone.0358954), *"Influence of arteries, vein and placenta interactions on the blood flow in the human umbilical cord,"* *PLOS ONE* 21(9):e0358954 (2026-09-24; PMID `42784647`; `PMC13607996`).
- **License & local pinning:** `CC BY 4.0`. Both Europe PMC JATS XML (`318,458` bytes, `SHA-256: 0ce84fbaef099398f32a86f5bfdc12216af64e113e179ed36f34da6d490e19bf`) and experimental supplement `pone.0358954.s004.xlsx` (`46,553` bytes, `SHA-256: d0bf1922500f09fb004093e0a23c1f4575a9ec8f4a85197d1bd092c148350264`) are verified locally in untracked `artifacts/machrafi-2026-human-umbilical-2026-12-06/` and are never redistributed in Git.
- **Extractor & inventory:** [src/wombmodels/machrafi_source.py](src/wombmodels/machrafi_source.py) (`audit-machrafi-source`), [config/source_inventories/machrafi_2026_human_umbilical_vein.json](config/source_inventories/machrafi_2026_human_umbilical_vein.json), and [tests/test_machrafi_source.py](tests/test_machrafi_source.py).

### Why this dataset matters for U01 / U02 / U05

Unlike earlier term-only or aggregate-summary human sources, `S4.xlsx` provides **88 individual, same-fetus paired first-trimester (`79–98 dGA`, ~11–14 weeks, CRL-dated) in-vivo human umbilical-vein pulsed-wave Doppler records** (528 velocity observations and 88 explicit `interface_sides` `measurement_pairs` validated through `observations.validate_dataset`). Across the cohort, mean umbilical-vein velocity increases from the placental insertion (`PL`, 5–15 mm from placental insertion: `6.51 ± 1.22 cm/s`) to the free-floating mid-cord loop (`FL`: `8.72 ± 1.38 cm/s`, paired delta `+2.21 ± 1.31 cm/s`, `+34%`) in **`84/88` (95.5%)** individual fetuses, accompanied by pulsatile venous velocity oscillations (`ΔV_FL = 0.75 ± 0.37 cm/s` vs true `ΔV_PL = 0.52 ± 0.29 cm/s`), empirically illustrating active arterial-to-venous mechanical pulse coupling through Wharton's jelly already in the human first trimester.

### Forensic catch: single-cell spreadsheet formula bug (`H43 = D43-E36`)

Auditing every row formula in `pone.0358954.s004.xlsx` uncovered a concrete published spreadsheet error on **Row 43 (Patient 35, `87 dGA`)**:

- Raw inputs: `VS,PL` (`D43`) = `6.47 cm/s`, `VD,PL` (`E43`) = `5.96 cm/s`, `VS,FL` (`F43`) = `7.86 cm/s`, `VD,FL` (`G43`) = `7.32 cm/s`.
- True `(VS - VD)_PL` = `6.47 - 5.96 = 0.51 cm/s`; true `(VS - VD)_FL` = `0.54 cm/s`; true `DELTA_(FL-PL)(VS-VD)` = `+0.03 cm/s`.
- **Recorded cell `H43`** instead contains formula **`=D43-E36`** (subtracting Patient 28's `E36 = 5.55 cm/s`!), yielding **`0.92 cm/s`** (`+0.41 cm/s` error).
- That single-cell defect propagates into:
  1. **Patient 35 cell `J43` (`DELTA_(FL-PL)(VS-VD)`):** recorded as **`-0.38 cm/s`** instead of true **`+0.03 cm/s`** (**sign flip**);
  2. **Published Table 2 `ΔV_PL`:** printed **`0.53 ± 0.30 cm/s`** (matching the buggy sheet `0.5293 ± 0.2959`) instead of true **`0.52 ± 0.29 cm/s`** (`0.5247 ± 0.2929`);
  3. **Section 3.2 paired oscillation delta:** printed **`0.22 ± 0.42 cm/s`** (matching sheet `0.2207 ± 0.4151`) instead of true **`0.23 ± 0.41 cm/s`** (`0.2253 ± 0.4106`).

All other eight Table 2 rows (`AG/J`, `VS,PL`, `VD,PL`, `VS,FL`, `VD,FL`, `ΔV_FL`, `Vmean,PL`, `Vmean,FL`) reconcile cleanly to printed Table 2 precision.

### Additional methodological qualifications

1. **Enrollment vs exclusion denominator wording (R02):** Section 2.2 states *"88 pregnant women were prospectively enrolled ... Twenty-six patients were excluded during follow-up due to poor ultrasound conditions, miscarriage, umbilical cord abnormalities, fetal anatomical anomalies, or delivery in another institution"*, whereas Table 2 and `S4.xlsx` both contain `N = 88` rows. Exact pre-exclusion enrollment total and per-cause exclusion counts are unresolved.
2. **No per-fetus vessel diameters:** Vein diameters (`D_PL = 1.30 ± 0.24 mm`, `D_FL = 1.29 ± 0.22 mm`) appear only as group text summaries in Section 3.2, preventing per-fetus conversion of Doppler velocities into volumetric flow (`mL/min`).
3. **Unlabelled Column B:** `S4.xlsx` Column B has an empty header `B1` and contains 81/88 populated 5-to-6-digit integer codes (7 blank); kept as unlabelled metadata without guessing.
4. **Cross-sectional in-vivo scope:** One ultrasound exam per pregnancy; no longitudinal developmental follow-up or artificial-placenta intervention.

---

## 2. Late-2026 umbilical-cord & AP hardware OA addendum screen

Structured inventory: [config/source_inventories/late_2026_umbilical_and_ap_hardware_addendum.json](config/source_inventories/late_2026_umbilical_and_ap_hardware_addendum.json).

- [**Heyer et al. (2026)**](https://doi.org/10.3389/fbioe.2026.1860486) (*Front Bioeng Biotechnol*, 2026-09-08, PMID `42774246`, `PMC13593832`, `CC BY 4.0`, RWTH Aachen artificial-placenta group): 14 ex-vivo reperfused term human umbilical cords (`37+0–39+3 weeks`; 7 autologous blood at 30% Hct, 7 NaCl). Exposes **2/7 blood-group cord hematoma exclusions** during constant-flow testing (`n = 5` for hemolysis), **`1.34 ± 0.25×` outer-diameter expansion** on reperfusion (`12.0 → 15.7 mm`), and **5/14 cords with anatomical constrictions/irregularities**. Pressure-drop tables reside in external PDF `DataSheet1.pdf` (not bundled).
- [**van Haren et al. (2026)**](https://doi.org/10.1186/s42490-026-00120-z) (*BMC Biomedical Engineering*, 2026-09-28, PMID `42806426`, `PMC13621680`, `CC BY-NC-ND 4.0`, TU Eindhoven / AquaWomb ecosystem): Non-biological hybrid fetal manikin for APAW clinician training; catalogs monitoring parameters, actuator trade-offs, and clinician realism assessments (`n = 7–22`). Non-biological training simulator only.
- [**Jin et al. (2026)**](https://doi.org/10.1038/s42003-026-10656-4) (*Communications Biology*, 2026-07-13, PMID `42443464`, `PMC13737210`, `CC BY-NC-ND 4.0`): Ex-utero 3D bionic mouse yolk-sac culture platform (0 XML tables; 5 external Excel supplements not downloaded).

## Reproduction commands

```sh
PYTHONPATH=src python3 -B -m wombmodels audit-machrafi-source \
  --xml artifacts/machrafi-2026-human-umbilical-2026-12-06/PMC13607996.fullTextXML.xml \
  --workbook artifacts/machrafi-2026-human-umbilical-2026-12-06/pone.0358954.s004.xlsx \
  --out artifacts/machrafi-2026-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/machrafi-2026-audit-2026-12-06 --strict
PYTHONPATH=src python3 -B -m wombmodels validate-observations \
  --dataset artifacts/machrafi-2026-audit-2026-12-06/input_dataset.json \
  --source-root . \
  --out artifacts/machrafi-2026-validated-2026-12-06
```
