# Wave G — External Colab 3D Coupled Reaction-Diffusion & Villous/Krogh Micro-Geometry Validation (Study 3.1)

- **Date:** 2026-12-29
- **Decision scope:** Decision **D29** external computational biophysics comparison validating Module 2A (`avascular-diffusion-benchmark`, `src/wombmodels/physics/reaction_diffusion.py`) in 3D (zero edits to `src/wombmodels/` or `pyproject.toml`; core runtime remains 100% pure Python standard library `dependencies = []`)
- **Authorship & review boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All Colab computations, local pure-stdlib verifications, and summaries below were agent-run under the owner's instructions and have **not** undergone independent external specialist review (**T05**/**T06** pending).
- **Non-clinical guardrails (enforced in every tracked JSON and receipt):** `biological_gates_advanced: 0`, `clinical_setpoints: false`, `procurement_authorized: false`, `protocol_instruction: false`, `cross_species_pooling: false`, `simulation_only: true`.

---

## 1. Purpose & Architectural Separation

Wave C Module 2A (`avascular-diffusion-benchmark`) solved the 1D symmetric slab, cylinder, sphere, and annular Krogh-cylinder coupled 4-species (`O2`, `Glucose`, `Lactate`, `CO2`) reaction-diffusion PDE with Davenport algebraic pH closure in pure Python stdlib. Four 3D geometric and boundary-condition questions exceeded interactive pure-stdlib CPU budgets:

1. **Study 3.1A (Asymmetric 3D Embryoid Morphometry):** Quantify how prolate elongation (`lambda in {1.0, 1.5, 2.0, 3.0, 4.0}`), oblate bilaminar flattening (`lambda_obl in {1.0, 2.0, 4.0}`), eccentric blastocyst cavitation (`Bondarenko 2023` fluid Mode `a` vs. impermeable Mode `b`), and C-shaped concave body curvature (`210 deg`, `R_bend / b = 2.2`) shift critical radii and hypoxic/acidotic volume fractions relative to 1D symmetric slab/cylinder/sphere limits across strictly separated mouse (`Aguilera-Castrejon 2021`, `Bondarenko 2023`) and human (`O'Rahilly & Müller 2010` + `Jauniaux 2000`) comparators.
2. **Study 3.1B (3D `5 mbar` Drum vs. Counterfactual `6.5 psi` Acidosis & Unreviewed Preprint `Lokshtanov 2026` Hyperoxia):** Test whether the `R_O2`-vs-`R_pH` hyperoxia-acidosis crossover persists across 3D sphere, prolate (`lambda = 3`), and curved C-embryo geometries and quantify the emerging `acidotic_yet_normoxic_volume_fraction_beta05`.
3. **Study 3.1C (Metabolic Heterogeneity & Bottom-Cap Occlusion × Finite-Biot Boundary Resistance):** Separate volume-matched radial OCR heterogeneity (`core_hot` vs. `uniform` vs. `shell_hot`), bottom-cap occlusion (`0%`, `25%`, `50%`) crossed with external mass-transfer resistance (`Bi in {inf, 10, 2}`), and the exact flat-floor hemisphere reflection-symmetry sanity check.
4. **Study 3.1D (Strictly Species-Separated 3D Villous/Krogh Capillary Arrays):** Compare equal-capillary-volume-fraction 1D circular Krogh, periodic hexagonal, periodic square, eccentric (`eps / R_K in {0.20, 0.40, 0.55}`), and 3D periodic-square helical capillaries with axial arterial-to-venous `pO2` depletion separately for `Homo sapiens` (`5.5 mM Glc`, `38.0 mmHg pCO2`, `1.0 mM Lac`) and `Mus musculus` (`22.2 mM Glc`, `35.83 mmHg pCO2`, `0.0 mM Lac`).

To preserve `dependencies = []` and all `105` tracked roadmap pins, every `JAX` script lives strictly outside `src/wombmodels/` under `scripts/colab/`:
- [generate_wave_g_parity_reference.py](../scripts/colab/generate_wave_g_parity_reference.py) — 100% pure-stdlib parity reference generator, path/guardrail sanitizer, and deterministic SHA-256 receipt builder/verifier.
- [study_3_1_3d_reaction_diffusion.py](../scripts/colab/study_3_1_3d_reaction_diffusion.py) — standalone `JAX float64` 3D conservative Shortley-Weller embedded-boundary FVM Newton-Krylov solver (`diag_ext * u + sum(w_f * (u - u_nbr))` flux-difference stencil + 2-pass true-residual SPD PCG refinement + smooth L2-merit damped Newton with `ptc_cooldown`).

Compact sanitized summaries (`86,549 B` total across `2` tracked JSON files, `< 250 KB` ceiling, zero host/VM paths, zero raw 3D voxel dumps) and a deterministic SHA-256 receipt are pinned in `config/colab_studies/wave_g_2026_12_29/`:
- [study_3_1_3d_diffusion_summary.json](../config/colab_studies/wave_g_2026_12_29/study_3_1_3d_diffusion_summary.json) (`84,864 B`)
- [receipt.json](../config/colab_studies/wave_g_2026_12_29/receipt.json) (`1,685 B`, pinning `4` core stdlib inputs + `3` Wave G files)

All tracked artifacts, all `16` pure-stdlib verification witnesses, exact 1D-vs-3D mathematical bracketing bounds, and clean-checkout CLI `avascular-diffusion-benchmark` + `verify-bundle --strict` replay are verified on every checkout by [test_colab_3d_diffusion_parity.py](../tests/physics/test_colab_3d_diffusion_parity.py) (`13/13` pure-stdlib tests, zero third-party imports).

---

## 2. Compute Provenance, Solver Design & Mandatory Stage 0 Gate

The final verified Study 3.1 run executed in a single clean command on a dedicated Google Colab Tesla T4 GPU (`JAX 0.11.1`, `jax_enable_x64 = True`, `standard` grid tier selected by the pilot timing governor: `n_compact = 48`, `n_elongated = 36` + `48` refinement checks, `n_blastocyst = 64`, `n_krogh_2d = 96`, `n_helical_3d = 64` + `96` refined human check) in **`1,506.2 s`** (**`0.55 CU`** run compute; total net account CU delta across all Wave G development/debugging and concurrent sibling activity was **`5.00 CU <= 25.0 CU`** budget, and the Wave G session was stopped immediately after download leaving `0` Wave G Colab sessions active). Across all **`1,105`** coupled 3D nonlinear solves, exact discrete global steady-state carbon conservation held to **`max_global_carbon_rel_residual = 3.31e-15`** (`302×` tighter than the `1e-12` hard abort floor).

| Stage 0 Sub-Gate | Verification Criterion | Measured Colab `JAX float64` Result |
| --- | --- | --- |
| **0A (Pointwise Kinetics & Davenport pH)** | `12` reaction/Jacobian states & `20` Davenport pH states `< 1e-13` vs. `reaction_diffusion.py` | Reaction **`2.78e-17`**, Davenport pH **`4.44e-15`** (max pH residual `2.56e-13`) |
| **0B (0th-Order Active-Dimension `D_dim` Check)** | Exact `0th`-order slab (`D_dim = 1`), cylinder (`D_dim = 2`), sphere (`D_dim = 3`) `< 1e-10` + octant symmetry `< 1e-12` | Slab **`8.24e-15`**, Cylinder **`1.11e-15`**, Sphere **`1.08e-15`**; full-vs-octant symmetry **`1.28e-16`** |
| **0C-i (1st-Order 3D Sphere)** | `O(h^2)` empirical order `p >= 1.8` across `N in {32, 64, 96, 128}` | **`p = 1.904`** |
| **0C-ii (Krogh-Erlang Inner Capillary Dirichlet)** | `r_cap = 5 um` Shortley-Weller `O(h^2)` order `p_L2 >= 1.8` (`N_xy in {48, 96, 144, 192}`) & `L_inf < 5e-4 mM` | **`p_L2 = 1.992`** (`L_inf = 3.27e-5 mM` at `N = 192`; `p_Linf = 1.652` due to `O(h^2 log(1/h))` `1/r^2` curvature at `r_cap = 5 um`) |
| **0C-iii (Krogh-Erlang Curved Outer Neumann)** | Outer `r = R_K` zero-flux curved boundary `p >= 1.3` & `L_inf < 1e-4 mM` (`N_xy in {48, 96, 144}`, full `V_i^SW`) | **`p = 1.472`**, **`L_inf = 5.79e-5 mM`** at `N = 144` (`2.4×` tighter than sub-cell-shrunk `V_i`; `L2` is non-monotonic across grids `1.31e-4 -> 3.01e-5 -> 4.66e-5 mM` under staircase outer-volume quantization while `L_inf` converges monotonically `2.92e-4 -> 1.04e-4 -> 5.79e-5 mM`) |
| **0D (Coupled Nonlinear 3D Sphere vs. Module 2A 1D)** | `R in {200, 300} um`, `N in {32, 64, 96, 128}` (`< 0.5%` at `N = 96`, `< 0.3%` at `N = 128`); `N = 64` 4-threshold `R_crit < 1.0%` | `R = 300 um` `N = 128` max rel diff **`0.096%`** (`9.63e-4`); `N = 64` `R_crit` max rel diff **`0.080%`** (`r_O2`: `335.36` vs. `335.09 um`; `N = 96` spot check `335.15 um` = `0.017%`) |

*Exact symmetry note:* `1/8`-octant (`sphere`, `prolate`, `oblate`, `core_hot`, `shell_hot`, `flat-floor hemisphere`) and `1/4`-quadrant (`cavitated blastocyst`, `curved C-embryo`, `bottom-cap occluded sphere`) reflection domains are mathematically identical to full 3D (`1.28e-16` Stage 0B parity) and preserve identical `standard`-tier grid spacing `h`, while Stage 0B and Study 3.1D periodic/helical Krogh lattices run on full 3D domains.

---

## 3. Study 3.1A — Asymmetric 3D Embryoid Morphometry (Strictly Species-Separated)

- **Prolate Ellipsoids (`lambda = a / b in {1.0, 1.5, 2.0, 3.0, 4.0}`):** Strictly bracketed by pure-stdlib 1D cylinder (`geometry = 1`) and sphere (`geometry = 2`) limits in both species:
  - `Mus musculus` (`mouse_aguilera_21pct_5mbar`, 1D sphere `335.09 um`, 1D cylinder `278.67 um`): `b_crit_O2` contracts monotonically `335.56 -> 303.71 -> 292.07 -> 284.53 -> 282.09 um` (`-15.9%` at `lambda = 4`), while equal-volume spherical radius expands `335.56 -> 447.79 um` (`+33.4%`); `b_crit_pH(beta=0.5)` contracts `566.61 -> 469.36 um`.
  - `Homo sapiens` (`human_jauniaux_17p9mmHg_5p5mM`, 1D sphere `121.99 um`, 1D cylinder `101.17 um`): `b_crit_O2` contracts `122.12 -> 110.44 -> 106.27 -> 103.52 -> 102.47 um`; `b_crit_pH(beta=0.5)` contracts `593.86 -> 493.11 um`.
- **Oblate Bilaminar Discs (`Homo sapiens`, `lambda_obl = a / c in {1.0, 2.0, 4.0}`):** Strictly bracketed by 1D slab (`73.73 um` O2 / `344.56 um` pH) and 1D sphere (`121.99` / `593.39 um`): `c_crit_O2` contracts `122.12 -> 87.01 -> 76.81 um` (`-37.1%` at `lambda_obl = 4`), and `c_crit_pH(beta=0.5)` contracts `593.86 -> 420.16 -> 364.66 um`.
- **Concave Curved C-Shaped Embryo (`210 deg`, `R_bend / b = 2.2`):** Inner-bend concave focusing pushes `b_crit` slightly below even a straight `lambda = 4` prolate cylinder (`277.58` vs. `282.09 um` mouse O2, `459.58` vs. `469.36 um` mouse pH; `100.73` vs. `102.47 um` human O2). Elongated grid refinement (`N_minor = 36 -> 48`) confirms **`0.041%`** (`prolate_lam3`) and **`0.029%`** (`curved_c`) discretization drift.
- **Cavitated Eccentric Blastocyst (`Mus musculus`, `Bondarenko 2023`, `11.1%` cavity volume fraction):** At physical E5.5–E6.5 scale (`b = 32.5 um`), all three models remain completely normoxic (`min O2 = 0.1899–0.1906 mM`, `0%` hypoxic). Under stress-test scaling to critical size, an internal fluid cavity (Mode `a`, `D_fluid = 1.5× D_tissue`, `q = 0`) provides **`1.166×`** O2 radius relief (`344.89` vs. `295.77 um` solid) and an impermeable cavity (Mode `b`) provides **`1.098×`** (`324.85 um`, Mode `b` `N_minor` grid sensitivity `0.205%`).
- **Species-Separated 3D Atlases (`Aguilera-Castrejon 2021` `216` cells & Human `CS5–CS11`):** In mouse, `In utero E8.5` (`L = 1,244 um`, `5% O2` `5 mbar`) already develops `20.2%–41.5%` hypoxic volume (`lambda = 3` vs. `lambda = 2`), climbing to `39.0%–55.9%` at `E9.5` and `75.7%` acidotic volume (`lambda = 2`) at `E10.5`. In human (`Jauniaux 2000` `17.9 mmHg` `5.5 mM Glc`), bilaminar `CS5–CS6` (`c = 37.5–50.0 um`) and early `CS7` remain `0%` hypoxic, while `CS8` (`GL = 1,250 um`) crosses abruptly into `44.9%–61.2%` hypoxic volume (`CS9` `65.2%–75.9%` for `lambda = 3` vs. `lambda = 2`).

---

## 4. Study 3.1B — 3D `5 mbar` Drum vs. Counterfactual `6.5 psi` Acidosis & Separated Unreviewed Preprint `Lokshtanov 2026` Hyperoxia

| Regime (`Mus musculus`, strictly tagged by `source_tier`) | `source_tier` | `pH_bath` | Sphere `R_O2 / R_pH05` (`um`) | Prolate `lam=3` `b_O2 / b_pH05` (`um`) | Curved C `b_O2 / b_pH05` (`um`) | `R_pH05 < R_O2` Crossover | Curved C `b = 600 um` Hypoxic / Acidotic / **Acidotic-Yet-Normoxic** |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mouse_aguilera_21pct_5mbar` (`5 mbar`) | `peer_reviewed_animal` | `7.440` | `335.6 / 566.6` | `284.6 / 474.9` | `277.6 / 459.6` | `False` | `43.6% / 36.1% / 0.0%` |
| `mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2` (`6.5 psi`, fixed `5% CO2`) | `counterfactual_sensitivity` | **`7.275`** | **`401.1 / 381.1`** | **`340.0 / 319.4`** | **`331.4 / 308.9`** | **`True`** | `33.7% / 69.1% / ` **`35.5%`** |
| `mouse_counterfactual_hyperbaric_21pct_6p5psi_scaled_co2` (`6.5 psi`, isocapnic `3.42% CO2`) | `counterfactual_sensitivity` | `7.440` | `401.1 / 559.4` | `340.0 / 468.5` | `331.4 / 453.3` | `False` | `33.7% / 37.6% / 4.7%` |
| `mouse_lokshtanov_preprint_40pct_22mM_5mbar` (`40% O2`) | `unreviewed_preprint` | `7.440` | `454.2 / 553.4` | `384.5 / 463.1` | `374.8 / 448.0` | `False` | `26.1% / 38.4% / 12.3%` |
| `mouse_lokshtanov_preprint_80pct_33mM_5mbar` (`80% O2`) | `unreviewed_preprint` | `7.440` | **`631.0 / 550.4`** | **`533.0 / 461.6`** | **`519.0 / 446.7`** | **`True`** | `6.7% / 39.9% / ` **`33.3%`** |
| `mouse_lokshtanov_preprint_95pct_44mM_5mbar` (`95% O2`) | `unreviewed_preprint` | `7.440` | **`684.7 / 550.7`** | **`578.2 / 461.9`** | **`562.7 / 447.1`** | **`True`** | `2.5% / 40.1% / ` **`37.6%`** |

Key 3D findings:
- Applying `6.5 psi` at fixed `5% CO2` (`counterfactual_sensitivity`) flips all three 3D geometries into acidosis-first failure (`pH_bath = 7.275`, `35.5%` acidotic-yet-normoxic volume in curved C-embryo at `b = 600 um`); isocapnic `CO2` scaling (`3.42%`) restores `pH_bath = 7.440` and removes the crossover.
- Under separated `unreviewed_preprint` `Lokshtanov 2026` hyperoxia (`80%–95% O2` at `5 mbar`), hypoxia nearly vanishes (`43.6% -> 2.5%` in curved C at `b = 600 um`), yet **diffusive `CO2`/`H+` export remains bottlenecked** (`R_pH05` stays pinned near `447–462 um` on elongated shapes, and at `95% O2` even `beta_buf = 0` oxidative `CO2` alone crosses below `R_O2` on all 3 shapes), leaving **`37.6%`** of curved-embryo tissue volume **acidotic yet normoxic**.

---

## 5. Study 3.1C — Metabolic Heterogeneity & Bottom-Cap Occlusion × Finite-Biot Resistance

- **Volume-Matched Radial OCR Heterogeneity (`discrete_mean_ocr_factor in [0.999, 1.002]`):** Concentrating demand in the inner `r <= R/2` core (`2×` core / `0.857×` shell) contracts `R_crit_O2` by **`-16.0%`** in both mouse (`335.56 -> 281.71 um`) and human (`122.12 -> 102.63 um`) and `R_crit_pH05` by **`-16.2%`** (`566.61 -> 474.60 um`, `593.86 -> 497.48 um`). Shifting demand to the outer shell (`0.5×` core / `1.071×` shell) relaxes `R_crit_O2` by **`+12.7%`–`+13.0%`** (`378.01 um` mouse, `137.95 um` human).
- **Flat-Floor Hemisphere Symmetry Sanity Check:** Truncating a sphere on a flat zero-flux floor (`z >= 0`) reproduces the full-sphere critical radii to **`ratio = 0.99980`** (`0.020%` diff) on both mouse and human for both O2 and pH, proving reflection invariance.
- **Full-Sphere Bottom-Cap Occlusion (`0% / 25% / 50%`) × External Biot Number (`Bi in {inf, 10, 2}`, fixed `R_ref = 300 um`):** Per the design spec, external mass-transfer coefficients use a fixed reference length `R_ref = 300 um` (`k_{m,s} = Bi * D_s / R_ref`), so smaller embryos experience a smaller effective Biot number `Bi_eff = Bi * R / R_ref` at a given nominal `Bi` (explaining why human `R_crit ~ 122 um` contracts more strongly than mouse `R_crit ~ 335 um` at `Bi = 2`). Contraction is strictly monotone across every row and column: at `50%` bottom-cap occlusion alone (`Bi = inf`), `R_crit_O2` drops to **`53.0%`** of the unoccluded sphere (`177.72 um` mouse, `64.77 um` human); combining `50%` bottom occlusion with unstirred-layer resistance (`Bi = 2`) collapses `R_crit_O2` to **`37.9%`** in mouse (`127.03 um`) and **`25.7%`** in human (`31.42 um`, `R_crit_pH05` to `42.2%`, `250.53 um`).

---

## 6. Study 3.1D — Strictly Species-Separated 3D Villous/Krogh Capillary Micro-Geometry Arrays

At matched capillary radius `r_cap = 5 um` and matched capillary volume fraction `(r_cap / R_K)^2` (`1.563%` at `40 um`, `0.694%` at `60 um`, `0.391%` at `80 um`), every `R_K` in both species obeys the exact geometric hypoxia ordering `min O2(1D circular) >= hex >= square >= eccentric(0.20) >= eccentric(0.40) >= eccentric(0.55)`:

| Track (`cross_species_pooling: false`) | `R_K` (`um`) | `1D` Circular `min O2` (`mM`, hyp%) | Hexagonal `min O2` (hyp%) | Square `min O2` (hyp%) | Eccentric `0.20` `min O2` (hyp%) | Eccentric `0.40` `min O2` (hyp%) | Eccentric `0.55` `min O2` (hyp%) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **Human** (`30 mmHg`, `5.5 mM Glc`, `38 mmHg pCO2`, `1 mM Lac`) | `40` | `0.02758` (`0%`) | `0.02736` (`0%`) | `0.02671` (`0%`) | `0.02406` (`0%`) | `0.02071` (`0%`) | `0.01773` (`0%`) |
| **Human** | `60` | `0.01025` (`0%`) | `0.00986` (`0%`) | `0.00885` (`0%`) | `0.00584` (`0%`) | **`0.00360` (`20.2%`)** | **`0.00240` (`32.3%`)** |
| **Human** | `80` | `0.00234` (`64.6%`) | `0.00207` (`65.2%`) | `0.00151` (`64.4%`) | `0.00077` (`58.8%`) | `0.00041` (`54.7%`) | `0.00027` (`59.0%`) |
| **Mouse** (`50 mmHg`, `22.2 mM Glc`, `35.83 mmHg pCO2`, `0 mM Lac`) | `40` | `0.05313` (`0%`) | `0.05288` (`0%`) | `0.05214` (`0%`) | `0.04907` (`0%`) | `0.04503` (`0%`) | `0.04123` (`0%`) |
| **Mouse** | `60` | `0.02928` (`0%`) | `0.02874` (`0%`) | `0.02724` (`0%`) | `0.02139` (`0%`) | `0.01489` (`0%`) | `0.01016` (`0%`) |
| **Mouse** | `80` | `0.00732` (`0%`) | `0.00673` (`0%`) | `0.00534` (`0%`) | **`0.00268` (`18.9%`)** | **`0.00142` (`31.1%`)** | **`0.00087` (`38.4%`)** |

- **Geometric Clustering False Reassurance:** At human `R_K = 60 um`, 1D circular Krogh, hex, and square lattices all predict `0%` hypoxia (`min O2 = 0.00885–0.01025 mM`), whereas `40%–55%` capillary clustering (`eps / R_K = 0.40–0.55`) drives **`20.2%–32.3%`** hypoxic tissue volume at identical vascular density. The same cliff appears in mouse at `R_K = 80 um` (`0%` 1D/hex/square vs. **`18.9%–38.4%`** eccentric).
- **3D Helical Tortuosity + Axial `pO2` Depletion (`R_K = 60 um`, `L_z = 250 um`, helix amplitude `0.25 R_K`):** In human (`40 -> 18 mmHg` axial `pO2`), the venous end crosses into focal hypoxia (`min O2 = 0.004820 mM`, `0.221%` hypoxic at `64^3`; refined `96^3` check across `878,544` active voxels gives `min O2 = 0.004831 mM` [`0.24%` agreement], `0.199%` hypoxic, carbon conservation `8.77e-16`), whereas mouse (`60 -> 25 mmHg`) drops from `0.02724` (straight square) to `0.01115 mM` while staying normoxic (`0%` hypoxic, carbon conservation `1.27e-16`).

---

## 7. Limitations, Attribution & Non-Clinical Boundary

- **Modeling & numerical limitations:** Study 3.1 solves steady-state diffusive transport with quasi-equilibrium algebraic Davenport pH closure (`beta_NB = 15.0 mM/pH`, `beta_buf in {0.0, 0.5}`, uniform cellular diffusivities and nominal metabolic presets) without interstitial advection, convective plasma flow, angiogenesis, or transient growth coupling. Stage `0C-ii` inner-capillary `L_inf` order (`1.652`) reflects known `O(h^2 log(1/h))` anisotropic `1/r^2` curvature at `r_cap = 5 um` while `L2` order achieves exact `1.992` (`L_inf = 3.27e-5 mM`); Stage `0C-iii` outer curved zero-flux Neumann uses full `V_i^SW` (`p = 1.472`, monotonic `L_inf` `2.92e-4 -> 1.04e-4 -> 5.79e-5 mM`, `2.4×` more accurate than shrinking `V_i` alone; `L2` error is non-monotonic `1.31e-4 -> 3.01e-5 -> 4.66e-5 mM` due to outer-boundary staircase volume quantization). Exact reflection symmetry (`1/8` octant / `1/4` quadrant) was used on symmetric geometries after verifying `< 1e-12` (`1.28e-16`) parity against full 3D in Stage 0B.
- **Software & primary research credits:** The external 3D solver uses open-source **JAX** (Bradbury et al., Apache-2.0) and **NumPy** strictly outside `src/wombmodels/`. Numerical methods and biological/anatomical comparators credit **Shortley & Weller (1938)**, **Krogh (1919)**, **Davenport (1974)**, **Aguilera-Castrejon et al. (2021)**, **Bondarenko et al. (2023)** (`PMC10476174`), **O'Rahilly & Müller (2010)**, **Jauniaux et al. (2000)** (`PMID 11106583`), and separated unreviewed preprint **Lokshtanov et al. (2026, bioRxiv)**.
- **No gates advanced:** Passing Stage 0 parity, `< 1e-12` carbon conservation, pure-stdlib witness recomputation (`16/16`), and 1D-vs-3D bracketing invariants establish mathematical and software properties of the diffusion models only — never prospective biological validation, physiological calibration, culture protocols, clinical setpoints, or procurement authorization (`0` gates moved; see [FRONTIER_VS_ESTABLISHED.md](FRONTIER_VS_ESTABLISHED.md) and [EVIDENCE.md](../EVIDENCE.md)).
