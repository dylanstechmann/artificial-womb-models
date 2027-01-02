# Wave I — External Colab 3D Cannula Taper, Y-Connector & Manifold Header CFD Hemolysis & Low-Shear Thrombosis Audit (Study 3.3)

- **Date:** 2027-01-02
- **Decision scope:** External 3D computational fluid dynamics (CFD) validation of Wave D Module 3A (`ap_oxygenator_hydraulics.py` / `ap_oxygenator_audit.py`) and Wave F Study 3.4A Pareto boundary witnesses (`study_3_4_pareto_summary.json`), strictly outside `src/wombmodels/` (zero edits to `src/wombmodels/`, `pyproject.toml`, or `schemas/*.json`; core runtime remains 100% pure Python standard library `dependencies = []`)
- **Authorship & review boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All Colab GPU computations, local pure-stdlib verifications, and summaries below were agent-run under the owner's instructions and have **not** undergone independent external specialist review (**T05**/**T06** pending).
- **Non-clinical guardrails (enforced in every tracked JSON and receipt):** `biological_gates_advanced: 0`, `clinical_setpoints: false`, `procurement_authorized: false`, `protocol_instruction: false`, `cross_species_pooling: false`, `simulation_only: true`.

---

## 1. Purpose & Architectural Separation

Wave D Module 3A (`src/wombmodels/engineering/ap_oxygenator_hydraulics.py`) modeled periviable artificial-placenta (AP) arterial/venous cannulae and extracorporeal conduits via 1D Hagen-Poiseuille viscous pressure drop plus lumped `minor_loss_k = 1.5` entry/exit losses and 1D wall-shear 3-law power-law hemolysis (`Giersiepen 1990`, `Heuser & Opitz 1980`, `Zhang 2011`, and `ASTM F1841` `NIH`). Wave F Study 3.4A identified the sharp allometric `24wk` periviable feasibility cliff separating single-artery `VA` from dual-artery `VAA` cannulation (`24wk_VAA` vs. `28wk_VA` Pareto boundary witnesses). Three 3D hydrodynamic and rheological questions exceeded 1D lumped-parameter theory:

1. **Study 3.3A (Entrance & Taper Shear Amplification):** Quantify how developing entrance boundary layers (`0 deg`) and hub-to-tip conical contractions (`5 deg`, `15 deg`, `30 deg`) at periviable `24wk` (`66.6 mL/min`, iso-allometric `ID = 0.8692 mm`, `Re = 245.1–490.1`) and Study 3.4A `E2` boundary scales (`24wk_VAA` `1.0347 mm` / `28wk_VA` `1.4180 mm`, `110.4 mL/min`) amplify peak shear (`tau_max / tau_w_1D`), pressure drop (`dP_3D / dP_1D`, implied `K_eff` vs. `minor_loss_k = 1.5`), and 3-law hemolysis (`HI_3D / HI_3D_Poiseuille` and full-cannula `HI_3D / HI_1D_wall`).
2. **Study 3.3B (Bifurcation / Y-Connector `VA` vs. `VAA` Secondary Flow & Apex Spike):** Simulate `30 deg`, `45 deg`, and `60 deg` Murray's-law Y-connectors in both splitting and `VAA` merging directions to quantify carina apex shear spikes, Dean secondary vortices, junction hemolysis amplification, and whether dual-artery `VAA` + `45 deg` Y-connector preserves a net pressure-drop and 3-law hemolysis advantage over single-artery `VA`.
3. **Study 3.3C (Oxygenator Manifold Header Expansion & Carreau-Yasuda Non-Newtonian Thrombosis Stasis):** Compare Newtonian vs. Carreau-Yasuda shear-thinning blood-analog rheology (`gamma_dot < 50 s^-1`, Cho & Kensey 1991 parameters) across sudden (`90 deg`) vs. tapered (`45 deg`, `15 deg`) `4.0×` (`12.8 mm`) and compact `2.5×` (`8.0 mm`) headers feeding a Brinkman porous hollow-fiber bed at `24wk` and `28wk`, mapping the hemolysis-vs-low-shear-stasis (`tau < 0.1 Pa`, `gamma_dot < 50 s^-1`, backflow, fiber-bed velocity `CV`) trade-off envelope with strictly separated conceptual literature anchors (`Kosaka 2025`, `Charest-Pekeski 2022`, `Schubert 2026`; `cross_species_pooling: false`, `simulation_only: true`).

To keep `src/wombmodels/` 100% pure stdlib, every `JAX` CFD script lives strictly under `scripts/colab/`:
- [generate_wave_i_cfd_parity_reference.py](../scripts/colab/generate_wave_i_cfd_parity_reference.py) (`39,694 B`) — 100% pure-stdlib Stage `0A`–`0D` parity generator, host/VM/dict-key sanitizer, and deterministic SHA-256 receipt builder/verifier.
- [study_3_3_3d_cannula_cfd.py](../scripts/colab/study_3_3_3d_cannula_cfd.py) (`114,947 B`, byte-identical to what executed on GPU) — standalone `JAX float64` He & Luo (1997) incompressible shifted-population D3Q19 TRT/Regularized LBM solver with Bouzidi (2001) convex curved walls, 5-step implicit Newton Carreau-Yasuda viscosity, Guo-Zheng-Shi (2002) open BCs, implicit Brinkman porous fiber bed, dual Eulerian/RK4-Lagrangian 3-law hemolysis, and pilot CU budget governor (`<= 25.0 CU`).

Compact sanitized summaries (**`111,457 B`** total across `2` tracked JSON files, `< 250 KB` ceiling, `0` host/VM paths, zero timestamps in `receipt.json`, zero raw 3D voxel dumps) are pinned in `config/colab_studies/wave_i_2027_01_02/`:
- [study_3_3_3d_cannula_cfd_summary.json](../config/colab_studies/wave_i_2027_01_02/study_3_3_3d_cannula_cfd_summary.json) (`109,939 B`)
- [receipt.json](../config/colab_studies/wave_i_2027_01_02/receipt.json) (`1,518 B`, pinning `3` core stdlib inputs + `3` tracked Wave I CFD files)

All tracked artifacts, all `18` pure-stdlib-recomputable verification witnesses (`< 1e-9`), Stage `0A`–`0D` convergence/tolerance gates, and physical shear/stasis invariants are verified locally by [test_colab_3d_cannula_cfd_parity.py](../tests/engineering/test_colab_3d_cannula_cfd_parity.py) (`11/11` pure-stdlib tests, zero third-party imports).

---

## 2. Compute Provenance, Solver Design & Mandatory Stage 0 Gate

The verified Study 3.3 run executed in a single clean uninterrupted job on Google Colab Tesla T4 GPU (`JAX 0.11.1`, `jax_enable_x64 = True`). After the pilot timing governor timed `pilot_24wk_vaa_15deg_D18` (`89.7 s`, scaled `D = 20` estimate `93.0 s` -> projected `standard` run `4,475 s` / `2.73 CU`), it selected the bounded **`compact`** tier (`d_taper_lu = 16`, `d_taper_ref_lu = 22`, `d_y_art_lu = 14`, `d_hdr_in_lu = 8`). All **`35`** 3D open-domain solves (plus `7` periodic Stage `0A`/`0B` solves) completed in **`2,414.7 s`** (**`1.48 CU`** estimated run compute; actual account CU balance delta `4,162.77 -> 4,161.29 = 1.48 CU <= 25.0 CU` ceiling; `womb-wave-i-cfd` was stopped immediately after downloading, leaving `0` Wave I Colab sessions active).

| Stage 0 Sub-Gate | Verification Criterion | Measured Colab `JAX float64` Result |
| --- | --- | --- |
| **0A (Offset Channel & 3D Circular Poiseuille Pipe)** | Bouzidi channel `p >= 1.90`; 3D pipe `D in {16, 24, 32, 48}` monotone `O(h^2)` (`p >= 1.8`), `dP`/`tau_w < 0.5%`, `div u < 1e-10` | Channel **`p = 2.0000`**; 3D pipe `u_L2`: `2.315e-3 -> 1.052e-3 -> 2.439e-4 -> 2.268e-4` (**`p_16_48 = 2.115`**, `p_24_48 = 2.214`); at `D = 48`: `dP_err = 0.037%`, `tau_w_err = 2.52e-7`, `max |div u| = 2.40e-12` |
| **0B (Carreau-Yasuda 3D Pipe vs. 1D Radial ODE)** | `D in {16, 24, 32}` flow, radial `u_L2`, and `tau_w < 0.5%` vs. 33-point pure-stdlib 1D radial ODE | At `D = 32`: `Q_err = 0.075%`, `u_L2 = 0.047%`, `tau_w_err = 1.44e-5`, resolving `mu in [6.69, 53.11] mPa*s` (`D = 24` intermediate staircase bump `Q_err = 0.566%` converges cleanly at `D = 32`) |
| **0C (Gradual Conical Taper + `VA -> VAA` Halving)** | Half-angle `1.91 deg <= 3 deg` vs. lubrication integral (`< 1.5%`) and exact `0.50×` `VAA / VA` halving (`< 0.5%`) | `VA` `1.50627` vs. `1.51056 Pa` (**`0.285%`**, `mass_err = 1.18e-3`); `VAA` `0.75327` vs. `0.75528 Pa` (**`0.266%`**, `mass_err = 1.12e-3`); **`VAA / VA = 0.50009×`** (`9.20e-5` abs err) |
| **0D (Analytic Poiseuille 3-Law `HI` & `ASTM F1841` `NIH`)** | 3-law exact Beta-function Lagrangian & Garon-Farinas Eulerian `< 1e-3`; Grigioni dose subdivision `< 1e-12` | Max analytic rel err **`1.62e-7`**; max subdivision rel err **`1.72e-16`**; 3D LBM pipe Eulerian check `1.64%–1.97%` across all 3 laws |

---

## 3. Study 3.3A — Entrance & Taper Shear Amplification vs. Module 3A 1D Poiseuille (`1,042.3 s`)

Across both `24wk` iso-allometric sweeps (`d_tip = 0.8692 mm`, `d_hub = 1.565 mm`, `Q = 66.6 mL/min`) and Study 3.4A `E2` wall-boundary witnesses (`24wk_VAA` `1.0347 mm` and `28wk_VA` `1.4180 mm`, `110.4 mL/min`), developing entrance profiles and conical hub-to-tip contractions substantially amplify local peak shear and entrance pressure drop over 1D Hagen-Poiseuille:

| Case (`D_tip = 16`, plus `D_tip = 22` refinement) | `Re_tip` | `dP_3D` (`mmHg`) | `dP_3D / dP_1D_visc` | `dP_3D / dP_1D(K=1.5)` | Implied `K_eff` | `tau_w_1D` / `tau_max` (`Pa`, ratio) | Section `HI_z_3D / Pois` | Full-Cannula `HI_z_3D / 1D_wall` | Full `NIH_z` `3D / 1D` (`g/100L`) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `24wk_VAA_iso_straight_developing` (`0 deg`) | `245.1` | `10.793` | `1.364` | `0.824` | `0.833` | `30.13 / 64.89` (`2.154×`) | `1.161` | `0.564` | `0.0081 / 0.0144` |
| `24wk_VAA_iso_taper_5deg` | `245.1` | `14.498` | `1.791` | `1.091` | `1.850` | `30.13 / 50.87` (`1.688×`) | `1.211` | `0.567` | `0.0081 / 0.0144` |
| `24wk_VAA_iso_taper_15deg` (`D=16`) | `245.1` | `13.670` | `1.916` | `1.109` | `1.888` | `30.13 / 70.76` (`2.348×`) | `1.186` | `0.564` | `0.0081 / 0.0144` |
| `24wk_VAA_iso_taper_15deg_D22` (`44×44×258`) | `245.1` | `13.885` | `1.938` | `1.124` | `1.942` | `30.13 / 79.51` (`2.639×`) | `1.209` | `0.567` | `0.0081 / 0.0144` |
| `24wk_VAA_iso_taper_30deg` | `245.1` | `13.401` | `1.947` | `1.110` | `1.883` | `30.13 / 69.93` (`2.321×`) | `1.171` | `0.562` | `0.0081 / 0.0144` |
| `24wk_VA_iso_straight_developing` (`0 deg`) | `490.1` | `25.683` | `1.623` | `0.702` | `0.712` | `60.26 / 135.96` (`2.256×`) | `1.291` | `0.581` | `0.0210 / 0.0361` |
| `24wk_VA_iso_taper_5deg` | `490.1` | `39.805` | `2.459` | `1.077` | `1.706` | `60.26 / 123.63` (`2.052×`) | `1.364` | `0.584` | `0.0211 / 0.0361` |
| `24wk_VA_iso_taper_15deg` | `490.1` | `38.522` | `2.700` | `1.100` | `1.752` | `60.26 / 164.98` (**`2.738×`**) | `1.339` | `0.581` | `0.0210 / 0.0361` |
| `24wk_VA_iso_taper_30deg` | `490.1` | `37.713` | `2.739` | `1.092` | `1.730` | `60.26 / 155.41` (`2.579×`) | `1.302` | `0.577` | `0.0208 / 0.0361` |
| `24wk_VAA_e2_wall_boundary_taper_15deg` (`1.035 mm`) | `205.9` | `7.520` | `1.778` | `1.103` | `1.909` | `17.86 / 40.19` (`2.250×`) | `1.157` | `0.564` | `0.0036 / 0.0063` |
| `28wk_VA_e2_wall_boundary_taper_15deg` (`1.418 mm`) | `498.0` | `14.833` | `2.723` | `1.098` | `1.747` | `23.01 / 63.30` (`2.751×`) | `1.343` | `0.625` | `0.0032 / 0.0051` |

Key Study 3.3A findings:
- **Calibration check on Module 3A `minor_loss_k = 1.5`:** Straight developing pipes exhibit `K_eff = 0.71–0.85` (meaning `K = 1.5` is conservative by `15%–30%` for uniform bores), whereas **conical hub-to-tip contractions (`5–30 deg`) push `K_eff` to `1.71–1.94`**, exceeding Module 3A's lumped `K = 1.5` total pressure drop by **`+7.7%` to `+12.4%`**.
- **Peak corner shear & `150 Pa` RBC threshold:** In single-artery `24wk VA` (`tau_w_1D = 60.26 Pa`), `15 deg` and `30 deg` tapers drive local wall-corner shear to **`164.98 Pa` (`2.738×`)** and **`155.41 Pa` (`2.579×`)**, crossing the classical `150 Pa` sub-lethal RBC mechanical-damage threshold (`Hoyos Banchon 2025` / `Naseh 2026` context), whereas `24wk VAA` keeps peak shear at `50.87–79.51 Pa` (`<= 53%` of `150 Pa`).
- **Full-cannula 1D wall-shear conservatism:** Despite `+14%` to `+46%` local 3D section hemolysis amplification (`HI_z` `1.14×–1.36×`, `Giersiepen` up to `1.463×` vs. 3D Poiseuille), **Module 3A's 1D wall-shear model remains conservatively higher than full-cannula 3D Eulerian `HI`/`NIH`** (`full_cannula_hi_3d_over_1d_wall = 0.562–0.625`) because 1D wall-shear applies peak wall stress across the entire laminar core.
- **Grid refinement (`D_tip = 16 -> 22`, `24wk_VAA_iso_taper_15deg`):** `dP` shifts **`1.58%`**, section `HI_z` shifts **`2.21%`**, `tau_p99` shifts **`0.85%`** (`42.24 -> 42.60 Pa`), and `mass_err` halves (`1.18% -> 0.61%`), while single-voxel peak corner `tau_max / tau_w` sharpens from `2.348` to `2.639` as expected at a convex geometric corner.

---

## 4. Study 3.3B — Bifurcation / Y-Connector Secondary Flow, Apex Shear & Net `VA` vs. `VAA` Audit (`537.7 s`)

At `24wk` periviable scale (`d_art = 0.8692 mm`, Murray's-law trunk `d_trunk = 1.0951 mm`, `Q = 66.6 mL/min`, `Re_arm = 245.1`, `Re_trunk = 389.0`, `tau_w_1D = 30.13 Pa`), widening the bifurcation half-angle (`30 -> 45 -> 60 deg`) drives strictly stronger Dean secondary swirl, pressure loss, and junction hemolysis in both flow directions:

| Case (`D_art = 14`) | Angle / Dir | `dP_3D` (`mmHg`) | `dP_3D / dP_1D_visc` | `K_eff` | `tau_apex` (`Pa`, `/ tau_w_1D`) | Dean Swirl (`u_sec / u_bar`) | `HI_z / Pois` (`HI_g / HI_h`) | Backflow / Stasis (`tau < 0.1 Pa`) | `mass_err` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `24wk_Y_split_30deg` | `30 deg` split | `4.276` | `0.913` | `-0.117` | `186.52` (**`6.190×`**) | `0.1324` | `2.124` (`2.554 / 1.864`) | `0.000% / 0.000%` | `2.48e-5` |
| `24wk_Y_split_45deg` | `45 deg` split | `4.790` | `1.023` | `0.031` | `149.89` (`4.975×`) | `0.1638` | `2.426` (`3.004 / 2.121`) | `0.000% / 0.000%` | `5.20e-2` |
| `24wk_Y_split_60deg` | `60 deg` split | `7.054` | `1.507` | `0.685` | `145.88` (`4.842×`) | **`0.2137`** | **`2.472`** (`3.055 / 2.226`) | `0.253% / 0.000%` | `3.78e-3` |
| `24wk_Y_merge_VAA_30deg` | `30 deg` merge | `8.840` | `1.888` | `1.201` | `91.37` (`3.032×`) | `0.0971` | `1.474` (`1.619 / 1.389`) | `0.000% / 0.000%` | `1.61e-3` |
| `24wk_Y_merge_VAA_45deg` | `45 deg` merge | `9.433` | `2.015` | `1.372` | `96.48` (`3.202×`) | `0.1398` | `1.796` (`2.065 / 1.655`) | `0.000% / 0.000%` | `6.25e-2` |
| `24wk_Y_merge_VAA_60deg` | `60 deg` merge | `10.125` | `2.162` | `1.572` | `125.62` (`4.169×`) | `0.1869` | `2.170` (`2.608 / 1.962`) | `0.069% / 0.000%` | `1.11e-3` |

- **Splitting vs. Merging Asymmetry:** Splitting flow impinges directly onto the sharp carina apex (`tau_apex = 145.9–186.5 Pa`, `4.84×–6.19×` `tau_w_1D`, driving `HI_z` to `1.16×–1.35×` even 1D wall-shear inside the short junction), whereas `VAA` merging flow distributes shear more gently (`91.4–125.6 Pa`, `3.03×–4.17×`) at the cost of higher opposing-jet mixing pressure drop (`8.84–10.13 mmHg`, `K_eff = 1.20–1.57`). High cannula velocities prevent `tau < 0.1 Pa` thrombosis stasis (`0.000%`) across all six Y-connectors; tiny focal separation bubbles emerge only at `60 deg` (`0.069%–0.253%` backflow).
- **Net `VA` vs. `VAA + 45 deg Y-Connector` Verdict:** Combining the `15 deg` tapered `24wk VAA` cannula with the `45 deg` merging Y-connector yields **`23.10 mmHg`** vs. **`38.52 mmHg`** for single-artery `VA` (`-40.0%` lower, `vaa_preserves_dp_advantage: true`) and cuts cumulative 3-law hemolysis across every law: **`(VAA + Y45) / VA = 0.406×`** (`Giersiepen 1990`), **`0.515×`** (`Heuser & Opitz 1980`), and **`0.479×`** (`Zhang 2011`). Dual-artery `VAA` therefore preserves roughly half-scale pressure and hemolysis relief even after penalizing the 3D Y-junction.

---

## 5. Study 3.3C — Oxygenator Manifold Header Expansion & Carreau-Yasuda Thrombosis Stasis (`560.6 s`)

Expanding `3.2 mm` extracorporeal tubing into `4.0×` (`12.8 mm`) and compact `2.5×` (`8.0 mm`) manifold headers feeding an implicit Brinkman hollow-fiber bed (`k = 1.8e-9 m^2`, `d_in_lu = 8`) exposes a dramatic non-Newtonian low-shear thrombosis-stasis regime (`cross_species_pooling: false`, `simulation_only: true`):

| Case (`24wk = 66.6`, `28wk = 110.4 mL/min`) | Rheology | `Vol` (`mL`) / `t_res` (`s`) | `dP_tot` (`mmHg`) | Stasis (`tau < 0.1 Pa`) | Low Shear (`gdot < 50 s^-1`) | Backflow (`u_z < 0`) | `mu_avg / mu_inf` (`max`) | Bed Face `CV` | Header `HI_z` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `24wk_hdr_4x_sudden_90deg` | Newtonian | `1.620 / 1.459` | `0.626` | `72.90%` | `83.67%` | `67.12%` | `1.00×` (`1.00×`) | `0.178` | `1.123e-8` |
| `24wk_hdr_4x_sudden_90deg` | **Carreau-Yasuda** | `1.620 / 1.459` | `1.459` | **`60.78%`** | **`86.38%`** | **`69.54%`** | **`3.39×`** (`15.98×`) | **`0.272`** | `1.538e-8` |
| `24wk_hdr_4x_taper_45deg` | Carreau-Yasuda | `1.876 / 1.690` | `1.494` | `59.43%` | `86.17%` | `65.86%` | `3.27×` (`11.79×`) | `0.281` | `1.483e-8` |
| `24wk_hdr_4x_taper_15deg` | Newtonian | `2.610 / 2.352` | `0.616` | `74.65%` | `87.44%` | `55.90%` | `1.00×` (`1.00×`) | `0.132` | `9.021e-9` |
| `24wk_hdr_4x_taper_15deg` | **Carreau-Yasuda** | `2.610 / 2.352` | `1.473` | `64.25%` | **`91.70%`** | `44.93%` | **`4.63×`** (`15.86×`) | `0.324` | `1.288e-8` |
| `24wk_hdr_2p5x_sudden_90deg` | Newtonian | `0.390 / 0.351` | `0.991` | `44.03%` | `60.66%` | `54.49%` | `1.00×` (`1.00×`) | `0.185` | `9.754e-9` |
| `24wk_hdr_2p5x_sudden_90deg` | **Carreau-Yasuda** | `0.390 / 0.351` | `1.677` | `29.63%` | `63.94%` | `54.47%` | `2.15×` (`15.09×`) | `0.166` | `1.395e-8` |
| `24wk_hdr_2p5x_taper_15deg` | Newtonian | `0.626 / 0.564` | `0.998` | `45.44%` | `59.54%` | `36.35%` | `1.00×` (`1.00×`) | `0.415` | `8.879e-9` |
| `24wk_hdr_2p5x_taper_15deg` | **Carreau-Yasuda** | `0.626 / 0.564` | `1.728` | **`33.83%`** | **`63.44%`** | **`25.27%`** | `2.66×` (`11.14×`) | `0.238` | `1.298e-8` |
| `28wk_hdr_4x_sudden_90deg` | Carreau-Yasuda | `1.620 / 0.880` | `2.028` | `41.62%` | `74.24%` | `67.89%` | `2.72×` (`15.99×`) | `0.247` | `3.813e-8` |
| `28wk_hdr_4x_taper_15deg` | Carreau-Yasuda | `2.610 / 1.419` | `2.050` | `43.25%` | `73.97%` | `59.35%` | `2.58×` (`8.65×`) | `0.206` | `3.304e-8` |

Key Study 3.3C findings (Hemolysis-vs-Stasis Envelope):
- **Thrombosis stasis dominates header physics (`~500×` lower `HI` than cannulae):** Header `HI_z` (`8.88e-9` to `3.81e-8`) is negligible relative to periviable arterial cannulae (`~7.0e-6` to `1.8e-5`), whereas `4.0×` `24wk` headers trap **`86.4%–91.7%`** of fluid below `gamma_dot < 50 s^-1` (`59.4%–64.3%` below `tau < 0.1 Pa`, `44.9%–69.5%` axial backflow), thickening blood viscosity **`3.27×–4.63×` `mu_inf`** on average.
- **Why Newtonian header CFD misleads:** Carreau-Yasuda rheology simultaneously raises low-shear-rate stasis (`+2.7` to `+4.9` percentage points across all cases), roughly doubles total header+bed pressure drop (`0.626 -> 1.459 mmHg` at `24wk 4× 90 deg`), and degrades `4×` fiber-bed face uniformity (`bed_CV = 0.132–0.178` Newtonian vs. **`0.272–0.324`** Carreau-Yasuda — conceptually relevant to `Schubert 2026`'s `-21.5%` area-effectiveness / wall-shunt shortfall), while the raw `tau < 0.1 Pa` fraction drops (`72.90% -> 60.78%`) only because shear-thickened viscosity inflates `tau = mu(gdot) * gdot` at identical sluggish shear rates. Evaluating clotting stasis therefore requires tracking **both** `tau < 0.1 Pa` and `gamma_dot < 50 s^-1` + recirculation backflow together.
- **Compact expansion (`2.5×`) beats tapering an oversized (`4.0×`) plenum:** Tapering a `4×` header from `90 deg` to `15 deg` cuts jet recirculation backflow (`69.54% -> 44.93%`) and recovers diffuser static pressure, **but expands header priming volume `+61%` (`1.620 -> 2.610 mL`) and raises `gamma_dot < 50 s^-1` stasis (`86.38% -> 91.70%`)**. By contrast, compacting the header to `2.5×` tapered `15 deg` (`0.626 mL`, `t_res = 0.564 s`) slashes `tau < 0.1 Pa` stasis from **`60.78%` to `33.83%`**, cuts recirculation backflow by **`63.7%` (`69.54% -> 25.27%`)**, and drops `gamma_dot < 50 s^-1` from `86.38%` to `63.44%` at slightly lower `HI_z` (`1.298e-8` vs. `1.538e-8`). Conceptually (without cross-species pooling), these non-Newtonian stasis mechanics contextualize why heparin-free `Ovis aries` circuits (`Kosaka 2025`, `55.6%` pre-14d attrition) and low-flow `Sus scrofa` circuits (`Charest-Pekeski 2022`, `4/13` UV occlusion) face acute low-shear clotting risk whenever oversized headers are paired with periviable flows.

---

## 6. Limitations, Attribution & Non-Clinical Boundary

- **Modeling & numerical limitations:** Study 3.3 solves steady, rigid-wall, laminar incompressible 3D CFD without pulsatile fetal cardiac waveforms (`Womersley` unsteadiness), compliant vessel distension, platelet activation/coagulation kinetics, oxygenator mass transfer, or red-blood-cell particulate Fåhræus-Lindqvist plasma skimming. The compact GPU tier (`d_taper_lu = 16`, `d_y_art_lu = 14`, `d_hdr_in_lu = 8`) keeps mass-flux error `<= 1.56%` across all Study 3.3A cannulae (`0.61%` at `D = 22`) and `<= 3.06%` across all Study 3.3C headers; on `45 deg` angled Y-connector ports, Cartesian staircase projection yields `5.20%` (split) / `6.25%` (merge) summed-arm mass offset while trunk flux matches nominal within `0.42%` (`q_trunk_over_nominal_flow = 0.9958–0.9993`; `30 deg` and `60 deg` stay `<= 0.38%`). On Study 3.3A, single-voxel `tau_max` at sharp geometric corners is resolution-sensitive (`2.35× -> 2.64×` from `D = 16 -> 22`) whereas `tau_p99` (`0.85%`), `dP` (`1.58%`), and Eulerian `HI_z` (`2.21%`) are grid-stable; RK4 Lagrangian streamlines in tapered sections show `90.8%–97.6%` exit fraction because `~2%–9%` of near-wall seeds terminate on curved Bouzidi wall voxels. In Study 3.3C tapered diffusers (`15 deg`), slight negative `dP_header` (`-0.020` to `-0.066 mmHg`) reflects physical Bernoulli static-pressure recovery across the expanding cross-section upstream of the porous fiber bed.
- **Software & primary research credits:** The external 3D CFD solver uses open-source **JAX** (Bradbury et al., Apache-2.0) and **NumPy** strictly outside `src/wombmodels/`. Numerical methods and hemolysis/rheology/comparative literature credit **He & Luo (1997)**, **Bouzidi et al. (2001)**, **Guo, Zheng & Shi (2002)**, **Latt & Chopard (2006)**, **Ginzburg et al. (2008)**, **Cho & Kensey (1991)**, **Garon & Farinas (2004)**, **Grigioni et al. (2005)**, **Giersiepen et al. (1990)**, **Heuser & Opitz (1980)**, **Zhang et al. (2011)**, **ASTM F1841**, **Hoyos Banchon et al. (2025)**, **Naseh et al. (2026)**, **Kosaka et al. (2025, PMC13608272)**, **Charest-Pekeski et al. (2022, PMC9356302)**, and **Schubert et al. (2026, PMC13672049)**.
- **No gates advanced:** Passing Stage `0A`–`0D` parity, pure-stdlib recomputation of all `18/18` witnesses (`< 1e-9`), and 3D shear/stasis invariants establish mathematical and software verification of the hydraulic models only — never prospective biological validation, clinical device design, clinical setpoints, protocol instruction, or procurement authorization (`biological_gates_advanced: 0`; see [FRONTIER_VS_ESTABLISHED.md](FRONTIER_VS_ESTABLISHED.md) and [EVIDENCE.md](../EVIDENCE.md)).
