# Late-2026 mechanobiology, human placental perfusion & AP hardware audit (Mikoshiba 2026, Loza 2026 & Dec 2026 addendum)

**Date:** 2026-12-06  
**Review status:** `candidate` (`human_review: "pending"`, AI-assisted primary-source extraction and bounded metadata screen; no author contacted; [EVIDENCE.md](EVIDENCE.md) unchanged; no biological or clinical gate advances; zero new dimensionless toy physics models per Decision **D24**).

---

## 1. Mikoshiba et al. (2026-11-27, `PMC13801654`) — Anisotropic compressive force & mouse A-P axis specification

- **Citation:** [**Mikoshiba et al. (2026)**](https://doi.org/10.1126/sciadv.aej0558), *"Uterine-derived anisotropic compressive force specifies the anterior-posterior axis orientation in the mouse embryo,"* *Science Advances* (2026-11-27; PMID `43084672`; `PMC13801654`).
- **License & local pinning:** `CC BY 4.0`. Raw NCBI PMC JATS XML (`184,535` bytes, `SHA-256: d4d4e70e29afc3eff0437c8fe4f277e4fb69f7ab14937e3456e295ea42dd411b`, `0` XML tables) is pinned locally in gitignored `artifacts/mikoshiba-2026-anisotropic-ave-2026-12-06/` and never redistributed in Git. Structured inventory: [config/source_inventories/mikoshiba_2026_anisotropic_ave_mechanobiology.json](config/source_inventories/mikoshiba_2026_anisotropic_ave_mechanobiology.json).
- **Companion code metadata (not downloaded):** [Figshare 33463120](https://doi.org/10.6084/m9.figshare.33463120) (`AVE_migration_program_code.zip`, `28,729` bytes, declared license `null` in Figshare API; not downloaded or executed).
- **Why this matters for T34 / G1 / G2 / U01 / U04:** Using *ex utero* whole-embryo culture under controlled anisotropic PDMS/agarose compression alongside *in utero* myometrial pharmacological perturbations (`n = 18–72` embryos from 2–6 mice per condition) and unilateral collagenase-gel compression (`n = 7/8` embryos positioning the AVE at the minor-axis end opposite the collagenase gel; Collagen IV imaging `n = 37` slices from 19 embryos, Watson–Wheeler `P < 0.001`), the authors demonstrate that **anisotropic compressive force induces localized Collagen IV basement-membrane accumulation that directs AVE migration toward the minor-axis end**. This provides direct peer-reviewed primary experimental motivation for **T34** (`mechanical-cue-model`) and confirms that in mice, early A-P axis specification is not governed solely by intrinsic genetic programs.
- **Explicit limits:** Mouse E5.5–E6.5 A-P axis initiation only; not post-E6.5 organogenesis, mouse live birth, human implantation, or continuous gestation.

---

## 2. Loza et al. (2026-08-25, `PMC13505339`) — Individual `n = 5` human *ex vivo* placental perfusion audit (`audit-loza-source`)

- **Citation:** [**Loza et al. (2026)**](https://doi.org/10.1002/pmf2.70363), *"Xenobiotic transfer of onabotulinumtoxinA using an ex vivo human placental perfusion model: A pilot study,"* *Pregnancy* (2026-08-25; PMID `42643799`; `PMC13505339`).
- **License & local pinning:** `CC BY-NC 4.0`. Raw NCBI PMC JATS XML (`55,322` bytes, `SHA-256: 9db1ed9a243081dcf425794017ce764c6e103e90064b7f6859944771a80124f0`) is verified locally in gitignored `artifacts/loza-2026-human-perfusion-2026-12-06/` and never redistributed in Git.
- **Extractor & inventory:** [src/wombmodels/loza_source.py](src/wombmodels/loza_source.py) (`audit-loza-source`), [config/source_inventories/loza_2026_human_placental_perfusion.json](config/source_inventories/loza_2026_human_placental_perfusion.json), and [tests/test_loza_source.py](tests/test_loza_source.py).

### Table 1 forensic extraction (`30` literal cells) & comparability gaps

| Trial | GA (dGA) | Birth-to-cannulation (min) | Maternal / fetal pH | Dosing | Fetal artery pressure (mmHg) | Maternal analytes sampled |
| --- | --- | ---: | --- | --- | --- | --- |
| `Trial 1` | `39w4d` (277) | 16 | `7.26 ± 0.04 / 7.29 ± 0.07` | `1 g/L / 100 units` | `32 ± 3` | No |
| `Trial 2` | `39w3d` (276) | 26 | `7.28 ± 0.07 / 7.30 ± 0.04` | `1 g/L / 100 units` | `26 ± 3` | No |
| `Trial 3` | `37w0d` (259) | 15 | `7.32 ± 0.06 / 7.27 ± 0.03` | `1 g/L / 200 units` | `25 ± 2` | No |
| `Trial 4` | `39w0d` (273) | 14 | `7.34 ± 0.03 / 7.31 ± 0.06` | `1 g/L / 200 units` | `47 ± 2` | Yes |
| `Trial 5` | `39w5d` (278) | 15 | `7.29 ± 0.08 / 7.34 ± 0.04` | `1 g/L / 200 units` | `42 ± 4` | Yes |

Key audit findings preserved in the validated candidate intake (`20` individual observations, `5` `interface_sides` `measurement_pairs`, `1` complete `cohort_coverage` block):
1. **Complete all-start disposition (`R02`):** `7` term cesarean placentas collected; `5` successfully perfused (`71.4%`); `2` excluded (`28.6%`: 1 failed fetal vasculature cannulation, 1 inability to maintain fetal artery pressure within `10–70 mmHg`).
2. **Asymmetric maternal sampling:** Maternal reservoir samples were analyzed ONLY in `Trials 4 and 5` (`n = 2/5`).
3. **Explicitly missing fetal time points (Figure 3 caption):** `Trial 1 (30 min)`, `Trial 4 (30 min)`, and `Trial 5 (60 min)`.
4. **Unexplained Trial 2 antipyrine drop:** Results describe antipyrine rising over 90 min then sharply declining before steady state in Trial 2, with no Trial 2 maternal sample to distinguish leakage from assay variance.
5. **Non-identifiability for transport fitting:** Quantitative antipyrine concentrations (plot-only in Figure 3), reservoir volumes, cotyledon weights/surface areas, and fluid-loss recoveries are absent from Table 1 and text.

---

## 3. Dec 2026 AP oxygenator, umbilical cannulation & stem-cell embryogenesis addendum (metadata-only)

Structured inventory: [config/source_inventories/dec_2026_ap_and_embryo_addendum.json](config/source_inventories/dec_2026_ap_and_embryo_addendum.json).

- [**Wu et al. (2026)**](https://doi.org/10.1038/s41586-026-11164-5) (*Nature*, epub 2026-10-14 / Dec 2026 issue, PMID `42875493`, paywalled): Continuous *ex utero* mouse embryo models initiated solely from chemically induced totipotent-like stem cells (`ciTotiSCs`) from morula/blastocyst into post-gastrulation stages. Mouse stem-cell model only; paywalled full text not retrieved.
- [**Kading, Roy et al. (2026-12-01)**](https://doi.org/10.1097/MAT.0000000000002913) (*ASAIO Journal*, PMID `43118062`, UCSF, paywalled): High-aspect-ratio microfluidic silicon membrane oxygenator prototype for artificial placenta applications targeting low prime volume and reduced systemic anticoagulation. Prototype hardware only; paywalled full text not retrieved.
- [**Li, Fusch et al. (2026-09-01)**](https://doi.org/10.1007/s10544-026-00842-w) (*Biomedical Microdevices*, PMID `42681104`, McMaster University, paywalled): Covalent antithrombin-heparin (ATH) surface modification on PDMS microfluidic single oxygenator units (SOUs) for artificial placenta lung-assist devices. Bench hemocompatibility scope only; paywalled full text not retrieved.
- [**Römer, Haalstra, van Galen, Ophelders et al. (2026-09-21)**](https://doi.org/10.3389/fphys.2026.1928360) (*Frontiers in Physiology*, PMID `42835456`, `PMC13635895`, `CC BY 4.0`, Paracelsus/Lübeck + TU Eindhoven AquaWomb): Mechanistic review of postnatal umbilical vessel closure pathways and targets to prolong patency for large-bore AP cannulation (`0` XML tables; review only).

## Reproduction commands

```sh
PYTHONPATH=src python3 -B -m wombmodels audit-loza-source \
  --source artifacts/loza-2026-human-perfusion-2026-12-06/PMC13505339.fullTextXML.xml \
  --out artifacts/loza-2026-audit-2026-12-06
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/loza-2026-audit-2026-12-06 --strict
PYTHONPATH=src python3 -B -m wombmodels validate-observations \
  --dataset artifacts/loza-2026-audit-2026-12-06/input_dataset.json \
  --source-root . \
  --out artifacts/loza-2026-validated-2026-12-06
```
