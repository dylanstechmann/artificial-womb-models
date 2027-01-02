# UNSENT Specialist Review Brief 3 — AP Oxygenator Hydraulics, Hemolysis & 100k Pareto Cliff (`T06` Track 3)

**Status:** **UNSENT INTERNAL DRAFT** (`no_author_contact = true`; no author, institution, clinician, vendor, or reviewer has been contacted; sending requires a separate explicit owner instruction).
**Target reviewer role:** Artificial-placenta / ECMO oxygenator engineering, umbilical cannulation hemodynamics, and blood-trauma / hemolysis metrology ([UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](../../UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md)).
**Authorship & epistemic boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All modeling, GPU sweeps, and forensic table audits below are **agent-run**; [EVIDENCE.md](../../EVIDENCE.md) reflects a `2026-12-08` owner curation pass with independent external specialist review (`T05`/`T06`) still pending. Strictly non-clinical and non-procurement: `biological_gates_advanced: 0` (`G1`–`G8` unchanged), `clinical_setpoints: false`, `protocol_instruction: false`, `procurement_authorized: false`, `all_prices_null: true`, `cross_species_pooling: false`, `simulation_only: true`.

---

## 1. Engineering Review Question

At `22–28 wk` human periviable scale (`~536 g` at `22–23 wk`), does the coupled `d^-4` umbilical-cannula resistance, `d^-3` wall-shear hemolysis, priming-volume, and `CO2`-clearance bottleneck structurally separate single-artery (`VA`) from dual-artery (`VAA`) architectures and rule out extrapolating term-cord or adult-porcine oxygenator benches into `G3` feasibility claims? What 3D CFD and non-biological mock-loop tests are required before any hardware specification?

We ask for a claim-by-claim **accept / revise / insufficient** verdict on our model envelopes and source audits — not clinical setpoints, device approval, or hardware quotations.

---

## 2. Quantified Engineering Benchmarks & Global Infeasibility Maps

Core engineering physics lives in `src/wombmodels/engineering/ap_oxygenator_hydraulics.py` (100% pure Python stdlib, `dependencies = []`, exact-byte `rerun-bundle` parity). External GPU sweeps live strictly under `scripts/colab/` and are checked locally against pure-stdlib witnesses to `< 1e-9`.

### A. Module 3A — Species-Separated Gas Exchange, `d^-4` Scaling Wall & Hemolysis Audit (`ap-oxygenator-benchmark`, `R-23`)
- **Gas-exchange & blood-gas verification (`6/6` pinned checks):** `NTU-ε` (`expm1`) + 1D axial RK4 ODE (`O(h^4)` convergence ratio `16.69`, conservation `1.01e-14 < 1e-12`) with strictly separated `human_fetal_hbf`, `adult_porcine_iso7199`, and `adult_bovine_invitro` Hill+Bohr and Davenport+Haldane curves (`9.95e-14 mmHg` analytic-Newton `pCO2` inversion). Never pools adult porcine benchtop blood with human `HbF`.
- **Term-to-Periviable `d^-4` Scaling Wall (`Hoyos Banchon 2025` vs. `Naseh 2026`, `R-08`):**
  - Dual-artery `VAA` halves per-artery viscous drop (`0.5000` factor; `-55.55%` total arterial drop, matching `Hoyos Banchon 2025`'s audited `-56.8%` across `14/14` measured term cords, where all-start attrition was `67 -> 15 -> 5` [`7.5%`]).
  - Scaling isometrically from term human weight (`3,343.3 g`, `1.6 mm` arterial ID) to `22–23 wk` periviable weight (`536.0 g`, `0.869 mm` scaled ID; `Naseh 2026` also showed `63/70 = 90%` initial UVC malposition) imposes an **`11.48×` fixed-length `d^-4` arterial resistance jump** (`6.24×` proportional length; `6.24×` fixed-flow wall shear), pushing `VA` arterial drop from `9.61 -> 103.97 mmHg` vs. `VAA` `4.31 -> 46.79 mmHg`.
- **Three-Law Hemolysis Envelope & Exact ASTM F1841 `NIH` Audit:** Evaluates `Giersiepen (1990)`, `Heuser & Opitz (1980)`, and `Zhang (2011)` with exact `0.0` subdivision invariance and physical `100%` loop-lysis saturation flags. Reproduces `Heyer et al. (2025, PMC12417390)` Eq. 1's **`1,000×` unit error** (`NIH = 0.1660` vs. literal printed `0.000166 g/100 L` on parsed XML `dpfHb = 54.33 mg/dL`, `V = 55 mL`, `dT = 180 min`, `Hct = 30%`, `Q = 70 mL/min`) plus `9.09%` (`5 × 1 mL / 55 mL`) unreplaced blood-draw priming depletion.
- **Forensic Hardware Anchors (`R-18`):** Captures `Schubert et al. (2026, PMC13672049)` (`n = 1` porcine-blood benchtop, `+57.10%` SC->DC gain, `5/5` missed OT targets, `"45.4 mmHg at 190 mmHg"` flow-unit typo) and `Blauvelt, Roy et al. (2025, PMC12478335 + DATA S1)` (adult `~70 kg` swine gas exchange vs. neonatal `~4 kg` non-porous glass mock at `10 mL/min`, Gen 2 missing O2/CO2/`<30 mmHg` targets, `1/4` no-heparin `5 h` thrombosis failure, `<1 h` pressure-port clotting).

### B. Wave F Study 3.4A — `100,000`-Design Global Pareto & Periviable Cliff (`R-26`)
Executed on Colab Tesla T4 GPU (`JAX float64`, Stage 0 parity `4.00e-13`, `24/24` witnesses `< 1e-9` pure-stdlib verified; [COLAB_GPU_COUNTEREXAMPLE_STUDIES_2026-12-29.md](../COLAB_GPU_COUNTEREXAMPLE_STUDIES_2026-12-29.md)), sweeping `25,000` Sobol designs per cohort (`12,500` hollow-fiber PMP + `12,500` microfluidic PDMS) strictly under `human_fetal_hbf`:

| Cohort (`human_fetal_hbf`) | Flow (`mL/min`) | Exact 4D Pareto | `E1` Joint Feasible | `E1` Periviable (`ID <= 0.90 mm`) | `E2` Joint Feasible (`PMP / PDMS`) | `E2` Periviable (`ID <= 0.90 mm`) | Giersiepen 240-min Saturated |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `24wk_VAA` | `66.6` | `233` | `4,010` (`16.04%`) | **`278 / 7,814`** (`3.56%`) | **`479`** (`58 / 421`) | `0 / 7,814` | `0` |
| `24wk_VA` | `66.6` | `218` | `2,475` (`9.90%`) | **`0 / 7,813`** (`0.00%`) | **`166`** (`18 / 148`) | `0 / 7,813` | `3` |
| `28wk_VAA` | `110.4` | `259` | `2,218` (`8.87%`) | `1 / 7,812` (`0.01%`) | **`89`** (`10 / 79`) | `0 / 7,812` | `14` |
| `28wk_VA` | `110.4` | `249` | `746` (`2.98%`) | **`0 / 7,812`** (`0.00%`) | **`2`** (`2 / 0`) | `0 / 7,812` | **`1,260`** (`5.04%`) |

*(Exploratory engineering envelopes only — not clinical setpoints: `E1`: prime `<= 35 mL`, `ΔP <= 60 mmHg`, `O2 >= 5.0`, `CO2 >= 4.0 mL/min`, `NIH_Zhang <= 0.10 g/100 L`; `E2`: `<= 20 mL`, `<= 35 mmHg`, `>= 6.0`, `>= 5.0`, `<= 0.05`.)*
- **Key findings:** (1) At `ID <= 0.90 mm`, `VA` has **`0`** feasible designs even under relaxed `E1`, while `VAA` retains `278 / 7,814` (`24-wk`); under `E2`, zero designs pass at `<= 0.90 mm` in any cohort. (2) At `28-wk` `E2`, `VAA` expands feasible design count **`44.5×`** (`89` vs. `2`) and cuts Giersiepen loop saturation **`90×`** (`1,260 -> 14`). (3) Microfluidic PDMS supplies `87.9%–88.8%` of `E2` `VAA` feasible designs because joint `ΔP` and `CO2` clearance dominate.

### C. Wave I External Colab Study 3.3 — 3D Cannula Taper, Y-Connector & Manifold CFD (`R-29`)
Executed on Colab Tesla T4 GPU (`JAX 0.11.1 float64`, `35` 3D open + `7` periodic solves, `2,414.7 s`, `1.48 CU <= 25.0 CU`, `11/11` pure-stdlib parity tests `0` skips, `18/18` witnesses `< 1e-9`; [COLAB_3D_CANNULA_CFD_VALIDATION_2027-01-02.md](../COLAB_3D_CANNULA_CFD_VALIDATION_2027-01-02.md)):
- **Study 3.3A (Entrance & Conical Tapers):** Tapered `K_eff = 1.71–1.94` exceeds Module 3A's lumped `K = 1.5` by `+7.7%–12.4%`, and `24-wk VA 15°` peaks at `164.98 Pa` (`2.738×` 1D Poiseuille wall shear; `D = 16 -> 22` refines `dP` `1.58%` and `HI_z` `2.21%`), while full-cannula 1D wall-shear hemolysis remains conservative (`0.562–0.625×`).
- **Study 3.3B (Bifurcation / Y-Connector `VA` vs. `VAA`):** Dual-artery `VAA + 45°` Y-connector preserves a `-40.0%` net pressure-drop advantage (`23.10` vs. `38.52 mmHg`) and `0.406–0.515×` 3-law `HI` relief over single-artery `VA` (`45°` angled-port `mass_err 5.20%–6.25%` transparently disclosed; trunk flux within `0.42%`).
- **Study 3.3C (Carreau–Yasuda Manifold Header Stasis):** A `4×` Carreau–Yasuda header traps `60.78%` `tau < 0.1 Pa` / `86.38%` `gamma_dot < 50 s^-1` (`mu_avg = 3.39×`, `69.54%` backflow) vs. a compact `2.5× 15°` tapered header (`33.83%` stasis, `25.27%` backflow, `-61%` volume), bounding the thrombosis-vs-hemolysis design envelope (`Kosaka 2025`, `Blauvelt 2025`, `Charest-Pekeski 2022`).

---

## 3. Interactive Verification — Live Explorer Deep-Links

Open locally (`python3 -m http.server --directory docs/explorer 8080`) or via GitHub Pages once merged to `main` (`https://dylanstechmann.github.io/artificial-womb-models/`):

- **Live AP Oxygenator & Wave F 100k Pareto Cliff:** [Studio 4 — Oxygenator](../explorer/index.html#studio=oxygenator) (`#studio=oxygenator`)
- **Periviable `24-wk` `VA` Cliff Preset:** [Studio 4 — 24-wk VA Cliff](../explorer/index.html#studio=oxygenator&preset=24wk_va_periviable_cliff) (`#studio=oxygenator&preset=24wk_va_periviable_cliff`)
- **Periviable `24-wk` `VAA` PDMS Feasible Preset:** [Studio 4 — 24-wk VAA PDMS](../explorer/index.html#studio=oxygenator&preset=24wk_vaa_pdms_feasible) (`#studio=oxygenator&preset=24wk_vaa_pdms_feasible`)
- **`28-wk` `VA` PMP Saturation Preset:** [Studio 4 — 28-wk VA PMP](../explorer/index.html#studio=oxygenator&preset=28wk_va_pmp_saturation) (`#studio=oxygenator&preset=28wk_va_pmp_saturation`)
- **Adult Porcine ISO 7199 Benchtop Preset (Separated Species):** [Studio 4 — Porcine ISO 7199](../explorer/index.html#studio=oxygenator&preset=porcine_iso7199_benchtop) (`#studio=oxygenator&preset=porcine_iso7199_benchtop`)

---

## 4. Requested Specialist Decisions (`accept / revise / insufficient`)

1. **Species & scale boundary (`R-08`, `R-18`, `R-23`):** Do you concur that `Hoyos Banchon 2025` term cords (`3,343 g`), `Schubert 2026` / `Heyer 2025` adult porcine blood benches, and `Blauvelt 2025` adult-pig vs. glass-mock runs cannot substantiate `~536 g` periviable `G3` performance without explicit `HbF` and `d^-4` scaling corrections?
2. **`VA` vs. `VAA` infeasibility wall (`R-26 [Study 3.4A]`):** Do our exploratory `E1`/`E2` bounds and `ID <= 0.90 mm` `VA` `0`-feasible cliff capture the true hydraulic/CO2/hemolysis binding constraints, or are additional blood-contact constraints (e.g., fibrin/platelet activation at `< 0.1 Pa` shear, umbilical vasospasm) missing from the first-order Pareto filter?
3. **3D CFD & non-biological benchtop qualification (Wave I Study 3.3 & MCL):** Should `HI_3D / HI_1D` amplification across tapers/Y-connectors and `tau < 0.1 Pa` manifold stasis be paired with water/glycerol (`Hb = 0`) mock-loop pressure-drop and `NTU` verification before any animal hemocompatibility testing?

**Primary source & software credits:** Giersiepen et al. (1990), Heuser & Opitz (1980), Zhang et al. (2011), ASTM F1841, Hoyos Banchon et al. (2025), Naseh et al. (2026), Heyer et al. (2024, 2025, 2026), Schubert et al. (2026), Blauvelt/Roy et al. (2025), Omecinski et al. (2023), Assali et al. (1960), Bonds et al. (1986), Kosaka et al. (2025), Charest-Pekeski et al. (2022); JAX (Bradbury et al., external only).
