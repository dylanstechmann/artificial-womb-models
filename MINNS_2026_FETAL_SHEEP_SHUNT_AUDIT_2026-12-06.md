# Minns et al. (2026, PMC13669406) fetal-sheep MRI hyperoxia & shunting audit — plus Crowson et al. (2026) placental CFD metadata screen

**Date:** 2026-12-06
**Review status:** `candidate` (`human_review: "pending"`, AI-assisted primary-source extraction and metadata screen; no author contacted; [EVIDENCE.md](EVIDENCE.md) unchanged; no biological or clinical gate advances).

---

## 1. Minns et al. (2026) primary-source JATS audit (`PMC13669406`)

- **Citation:** [Minns et al. (2026)](https://doi.org/10.1093/biolre/ioag165), *"Role of α-adrenergic activation during the hemodynamic response to maternal hyperoxygenation in fetal sheep,"* *Biology of Reproduction* 115(4):1281–1291 (epub 2026-08-04; PMID `42550489`; `PMC13669406`).
- **License & local pinning:** `CC BY 4.0`. Raw Europe PMC JATS XML (`144,343` bytes, `SHA-256: e9b5c9ca3a0407d037512c34f22c468354faf4c95cd3aa3760be4826f1e114c1`) is verified locally in untracked `artifacts/minns-2026-fetal-sheep-mri-2026-12-06/PMC13669406.fullTextXML.xml` and is never redistributed in Git.
- **Extractor & inventory:** [src/wombmodels/minns_source.py](src/wombmodels/minns_source.py) (`audit-minns-source`), [config/source_inventories/minns_2026_fetal_sheep_mri.json](config/source_inventories/minns_2026_fetal_sheep_mri.json), and [tests/test_minns_source.py](tests/test_minns_source.py).

### Why this source matters for U04 / U05 and T35

In eight acutely anesthetized in-utero Merino fetal sheep (3 males, 5 females; catheterized at 116–117 dGA; scanned at 120–124 dGA [Methods text states 123–124 dGA]), adding fetal phenylephrine during maternal hyperoxia increased ductus venosus flow, ascending-aortic output (`LVCO`), arterial `PaO2`, `SaO2`, and **overall fetal oxygen delivery (`fetal DO2`)**, yet **decreased carotid arterial flow and cerebral oxygen delivery (`cerebral DO2`)** while leaving ductus venosus / umbilical vein (`DV/UV`) shunt fraction unchanged. This is a direct empirical illustration of why T35 ([SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md](SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md)) refuses to treat combined oxygen/nutrient delivery or a single global marker as sufficient to diagnose branch-level redistribution.

### Exact Table 1 extraction (28 literal cells, `mean ± SD`)

| Endpoint (unit) | Conscious (`n = 7`) | MRI Normoxia (`n = 8`) | MRI Hyperoxia (`n = 8`) | MRI Hyperoxia + PE (`n = 8`) | Omnibus `P` |
| --- | --- | --- | --- | --- | --- |
| `PaO2` (`mmHg`) | `18.5 ± 2.4a` | `21.5 ± 2.0a` | `24.7 ± 2.5b` | `31.2 ± 5.0c` | `<0.0001` |
| `PaCO2` (`mmHg`) | `50.3 ± 2.0` | `54.7 ± 6.7` | `53.6 ± 11.7` | `52.3 ± 8.3` | `0.6767` |
| `pH` (`pH units`) | `7.381 ± 0.015a` | `7.292 ± 0.042b` | `7.281 ± 0.054b` | `7.251 ± 0.032b` | `<0.0001` |
| `SaO2` (`%`) | `54.6 ± 9.8a` | `59.1 ± 5.8ab` | `66.6 ± 4.4ac` | `74.8 ± 8.9c` | `0.0031` |
| `Hb` (`g/l`) | `100 ± 9ab` | `95 ± 11a` | `95 ± 12a` | `106 ± 10b` | `0.0019` |
| `Hct` (`%`) | `30 ± 3ab` | `28 ± 3a` | `28 ± 4a` | `31 ± 3b` | `0.0017` |
| `Lactate` (`mmol/l`) | `1.40 ± 0.37a` | `1.93 ± 0.46a` | `1.94 ± 0.50a` | `2.73 ± 1.01a` | `0.0082` |

### Key methodological qualifications exposed by the audit

1. **Anesthesia baseline confounding:** Moving from Conscious (`n = 7`) to anesthetized MRI Normoxia (`n = 8`; diazepam/ketamine induction, 1.5–2.5% isoflurane maintenance) lowers arterial `pH` by `-0.089` units (`7.381 → 7.292`, Bonferroni `a → b`, `P < 0.0001`) before any hyperoxia or phenylephrine challenge begins.
2. **Sample-size shifts across readouts:** Table 1 Conscious has `n = 7` (*"One blood gas sample is missing in the conscious state due to technical issues"*), and Figure 3 (`Hyperoxia + PE` vessel flows) drops to `n = 7` (*"complete vessel acquisition was not achieved for one fetus"*).
3. **Lactate omnibus vs post-hoc letter flag:** Table 1 prints mixed-effect omnibus `P = 0.0082` for lactate (`1.40 → 2.73 mmol/L`), yet every condition carries the identical Bonferroni letter `a` (no individual pairwise contrast survived Bonferroni adjustment). The extractor preserves both the omnibus `P` and exact letters verbatim.
4. **No raw per-fetus table in JATS XML:** Figures 1–4 plot individual data points only as graphics, and Data Availability states MRI images are available on request. No figure digitization or author contact was performed.
5. **Acute in-utero scope limit:** This is an acute anesthetized in-utero MRI perturbation, not an artificial placenta, chronic cannulation, or neonatal transition experiment.

---

## 2. Crowson et al. (Dec 2026) bounded metadata-only screen

- **Citation:** [Crowson et al. (2026)](https://doi.org/10.1371/journal.pcbi.1013965), *"The impact of placental structure on haemodynamics and fetal oxygen uptake,"* *PLOS Computational Biology*, 2026-12-01 (`CC BY 4.0`).
- **Inventory:** [config/source_inventories/crowson_2026_placental_cfd_screen.json](config/source_inventories/crowson_2026_placental_cfd_screen.json).
- **Verified open companion DOIs (DataCite metadata only — zero mesh downloads):**
  - Solver release (`Software`, `cc-by-4.0`, 2025): [Crowson (2025, v1.0.0)](https://doi.org/10.5281/zenodo.17580007) — `ZeeCr/NSB_sensitivity_solver_submission: v1.0.0` (compatible with idealized placental Gmsh geometry commit `ed6ada27190c28490663e8c2ef282c807a7bbb27`).
  - Figure data and 3D flow meshes (`Dataset`, `cc-by-4.0`, 2026): [Crowson (2026, dataset)](https://doi.org/10.5281/zenodo.18430960) — manuscript figure data, meshes, and flow-problem parameters.
- **Held-branch boundary:** Per [PROGRAM_PLAN.md](PROGRAM_PLAN.md) (*"Large raw data downloads without an eligible analysis"*), no Zenodo 3D CFD mesh archives were downloaded. The PLOS XML (`427,919` bytes, `0` tables) and DataCite records are cataloged strictly as candidate metadata for future human-reviewed U01–U03 transport analysis.

## Reproduction commands

```sh
PYTHONPATH=src python3 -B -m wombmodels audit-minns-source \
  --source artifacts/minns-2026-fetal-sheep-mri-2026-12-06/PMC13669406.fullTextXML.xml \
  --out artifacts/minns-2026-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/minns-2026-audit-2026-12-06 --strict
PYTHONPATH=src python3 -B -m wombmodels validate-observations \
  --dataset artifacts/minns-2026-audit-2026-12-06/input_dataset.json \
  --source-root . \
  --out artifacts/minns-2026-validated-2026-12-06
```
