# Kosaka et al. (2025, PMC13608272) EXTEND heparin-free Exp-Ox source-cell audit

**Audit date:** 2026-12-06
**Review status:** AI-assisted primary-source extraction; **human source review pending**. No author contacted; no `EVIDENCE.md` row promoted; no biological, clinical, or regulatory gate changed.
**Primary source:** [Kosaka et al., *ASAIO Journal* (2025-12-18)](https://doi.org/10.1097/mat.0000000000002624) (PMID `41408546`, `PMC13608272`), audited offline via [src/wombmodels/kosaka_source.py](src/wombmodels/kosaka_source.py) from locally pinned Europe PMC JATS XML bytes (`114,029` bytes, `SHA-256: 63089a15d2e437395b7cceee0c9e1e845674e05940626dde26be30e3ea488362`, retained only in gitignored `artifacts/kosaka-2025-heparin-free-2026-12-06/` and never redistributed due to the article's `CC BY-NC-ND 4.0` license).
**Structured inventory:** [config/source_inventories/kosaka_2025_heparin_free_extend.json](config/source_inventories/kosaka_2025_heparin_free_extend.json).

## Command

```sh
PYTHONPATH=src python3 -m wombmodels audit-kosaka-source \
  --source artifacts/kosaka-2025-heparin-free-2026-12-06/PMC13608272.fullTextXML.xml \
  --out artifacts/kosaka-2025-audit-2026-12-06
```

## Key findings surfaced beyond the abstract

1. **All-start denominator & 55.6% pre-14-day attrition (`R02`):** Results paragraph 1 states *"A total of 27 animals were enrolled; 15 died before the requisite 14 day period and were excluded from analysis (Table 1, Supplemental Digital Content, https://links.lww.com/ASAIO/B755). The remaining 12 animals completed the study and were included in the analysis: 6 in the heparin study and 6 in the heparin-free study."* The abstract reports only the 12 completing animals.
2. **Table 4 individual rows (Animals 1–12) and `n = 4` vs `n = 6` CT denominator:** All 107 table cells across Tables 1–4 were extracted verbatim (12 Table 1 + 24 Table 2 + 35 Table 3 + 36 Table 4). In Table 4, Heparin Animals 2 and 3 print `–` ("no studies performed") for CT Clot Burden, so the abstract's `3.91–29.94%` Heparin clot-burden range comes from **`n = 4`**, not `n = 6`. Recomputing group mean ± SEM from Table 4 run durations (`[29, 16, 26, 19, 17, 20]` and `[15, 24, 21, 16, 16, 22]`) reproduces Table 1 (`21.2 ± 2.1` and `19.0 ± 1.5` days) and both abstract CT ranges exactly.
3. **Residual heparin exposure in the "heparin-free" arm:** Materials and Methods disclose both a pre-heparinized circuit and continuous low-dose heparin (`0.25 IU/hour`) infused to maintain patency of pre- and post-membrane blood draw ports in *both* studies. This represents absence of systemic heparin infusion, not zero heparin exposure.
4. **Hemodynamic, baseline, and coagulation signals:**
   - **Table 1 baseline differences:** Male/female ratio `5/1` (heparin) vs `1/5` (heparin-free, `p = 0.040`); cannulation weight `0.82 ± 0.03` vs `0.93 ± 0.03 kg` (`p = 0.028`).
   - **Table 2 hemodynamics:** Lower MAP (`27.9 ± 0.5` vs `35.0 ± 0.4 mm Hg`, `p < 0.0001`) and lower heart rate (`196.2 ± 1.5` vs `202.8 ± 1.3 bpm`, `p = 0.005`) in the heparin-free arm; umbilical artery pH, pO2, pCO2, sO2, hemoglobin, and lactate show no statistically significant difference across the 12 completers.
   - **Table 3 consumptive coagulation trend & censoring:** In the heparin-free arm, platelets decline from `443.1 ± 88.7` (Day 0, `n=6`) → `139 ± 49.2` (Days 7–16, `n=4`) → `81 ± 13.2 × 10^3/µl` (Days 17–24, `n=3`) vs reference `586.0 ± 130.7`, while fibrinogen drops below the detection threshold (`< 50 mg/dl`) at Days 7–16 and 17–24 (vs `101.3 ± 4.7` reference). Sample sizes shrink across time windows (`n = 6 → 5 → 5` heparin; `n = 6 → 4 → 3` heparin-free), with single-animal cells (`‡`) and upper-censored PTT exclusions (`> 100 s`, `§`).
5. **No transition or postnatal follow-up:** Animals were euthanized at study endpoint or persistent sub-physiologic flow; no extubation, neonatal transition, organ-growth histology, or neurodevelopmental follow-up is reported.

## Table 4 arithmetic reconciliation

| Group | Run length n | Recomputed mean ± SEM (days) | Table 1 printed | Matches | CT clot assessed n (missing) | Recomputed CT range | Abstract range | Matches |
| --- | ---: | --- | --- | --- | --- | --- | --- | --- |
| `heparin` | 6 | `21.2 ± 2.1` | `21.2 ± 2.1` | yes | `4` (`2` missing: Animals 2, 3) | `3.91–29.94%` | `3.91–29.94%` | yes |
| `heparin_free` | 6 | `19.0 ± 1.5` | `19.0 ± 1.5` | yes | `6` (`0` missing) | `1.28–11.77%` | `1.28–11.77%` | yes |

## Proposed `EVIDENCE.md` row (pending owner human review — not yet promoted)

```markdown
| [Kosaka et al. (2025)](https://doi.org/10.1097/mat.0000000000002624) (`PMC13608272`) | Peer-reviewed ovine EXTEND Exp-Ox anticoagulation study | 91–93 dGA entry, >=14 d target (completer mean runs 21.2 ± 2.1 d heparin vs 19.0 ± 1.5 d heparin-free) | 27 lambs enrolled; 15 died before 14 days (55.6%) and were excluded (Supplemental Table 1 not bundled); 12 completers analyzed (6 vs 6). "Heparin-free" arm retained pre-heparinized circuit and 0.25 IU/h draw-port heparin. Table 4 CT clot-burden range in heparin arm (3.91–29.94%) has n=4 (Animals 2–3 unassessed) vs n=6 heparin-free (1.28–11.77%). Baseline sex/weight imbalances, lower MAP/HR, and progressive thrombocytopenia (443.1→81×10^3/µl) with <50 mg/dL fibrinogen in heparin-free arm. Terminal euthanasia; no neonatal transition or postnatal follow-up. See [KOSAKA_2025_HEPARIN_FREE_EXTEND_AUDIT_2026-12-06.md](KOSAKA_2025_HEPARIN_FREE_EXTEND_AUDIT_2026-12-06.md) |
```
