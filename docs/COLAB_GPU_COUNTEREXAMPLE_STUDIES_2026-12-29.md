# Wave F — External Colab Global Pareto/Infeasibility Sweep (Study 3.4) & Bayesian `NumPyro` NUTS Identifiability Audit (Study 3.2)

- **Date:** 2026-12-29
- **Decision scope:** Decision **D29** external computational comparison & counterexample mining (zero edits to `src/wombmodels/` or `pyproject.toml`; core runtime remains 100% pure Python standard library `dependencies = []`)
- **Authorship & review boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All Colab computations, local pure-stdlib verifications, and summaries below were agent-run under the owner's instructions and have **not** undergone independent external specialist review (**T05**/**T06** pending).
- **Non-clinical guardrails (enforced in every tracked JSON and receipt):** `biological_gates_advanced: 0`, `clinical_setpoints: false`, `procurement_authorized: false`, `cross_species_pooling: false`, `oracle_ground_truth_available_in_deployment: false`, `simulation_only: true`.

---

## 1. Purpose & Architectural Separation

Wave D (`ap-oxygenator-benchmark` Module 3A; `causal-state-estimation-benchmark` Module 3B) and Wave E (`closed-loop-ap-control-benchmark` Module 3C) established pure-stdlib engineering benchmarks and an opt-in `--scenario-config` counterexample replay contract (`schema_version: 1`) inside `src/wombmodels/engineering/`. Two global questions exceeded interactive pure-stdlib CPU budgets:

1. **Study 3.4 (Global Design-Space Infeasibility Walls & Adversarial Closed-Loop Corners):** Evaluate **`100,000`** coupled 8D oxygenator/cannulation designs across `24-wk` (`66.6 mL/min`) and `28-wk` (`110.4 mL/min`) `VA` and `VAA` regimes (`human_fetal_hbf`), plus **`100,000`** closed-loop/failover scenarios (`80,000` `T38` + `20,000` `T39`) and a `10,000`-replicate AR(1) confirmation-persistence sweep on synthetic `Ovis aries` dynamics, exporting shortlisted worst-case corners directly into Module 3C's `--scenario-config` hook.
2. **Study 3.2 (Global Nonlinear Bayesian `NumPyro` NUTS Identifiability Audit):** Move beyond Module 3B's *local* FIM/CRLB curvature to full multi-chain Bayesian posterior sampling (**`60,000`** post-warmup `float64` NUTS draws across `10` regime/dropout/drift/`T39`-handoff cells, `4` chains × `1,500` samples after `500` warmup) with exact implicit-function-theorem `@jax.custom_vjp` differentiation through `T37`/`T38`/`T39`, quantifying global `f_shunt`-vs-`fouling_scale` ridges, unmodeled flow-sensor drift bias, and `T39` post-settle washout, and exporting opposite-end `bulk_only` ridge twins as `--scenario-config` counterexamples.

To preserve `dependencies = []` and all `105` tracked roadmap pins, every `JAX`/`NumPyro` script lives strictly outside the installable package under `scripts/colab/`:
- [generate_parity_reference.py](../scripts/colab/generate_parity_reference.py) — pure-stdlib parity reference generator, path/guardrail sanitizer, Module 3C counterexample finalizer, and deterministic SHA-256 receipt builder/verifier.
- [study_3_4_pareto_and_control_sweep.py](../scripts/colab/study_3_4_pareto_and_control_sweep.py) — standalone JAX `float64` Study 3.4A/3.4B harness.
- [study_3_2_bayesian_nuts_identifiability.py](../scripts/colab/study_3_2_bayesian_nuts_identifiability.py) — standalone JAX `float64` + `NumPyro` NUTS Study 3.2 harness.

Compact sanitized summaries (`133,421 B` total across all `9` tracked JSON files, `< 250 KB` ceiling, zero host/VM paths, zero raw chain dumps) and a deterministic SHA-256 receipt are pinned in `config/colab_studies/wave_f_2026_12_29/`:
- [study_3_4_pareto_summary.json](../config/colab_studies/wave_f_2026_12_29/study_3_4_pareto_summary.json)
- [study_3_2_nuts_identifiability_summary.json](../config/colab_studies/wave_f_2026_12_29/study_3_2_nuts_identifiability_summary.json)
- [receipt.json](../config/colab_studies/wave_f_2026_12_29/receipt.json)

All `6` exported `--scenario-config` counterexamples live in `examples/colab_counterexamples/` and are verified on every clean checkout by [test_colab_counterexample_replay.py](../tests/engineering/test_colab_counterexample_replay.py) (`13/13` pure-stdlib tests, zero third-party imports).

---

## 2. Compute Provenance & Mandatory Stage 0 Float64 Parity Gate

Both Colab studies executed on Google Colab (`jax_enable_x64 = True`, zero NaNs, both Wave F sessions stopped immediately after download; total account CU delta across all concurrent projects during Wave F was **`2.22 CU`**, well below the `15.0 CU` Wave F budget):

| Study | Execution Backend | Software Versions | Wall Time | Stage 0 Parity Residuals (vs. pure-stdlib `src/wombmodels/`) |
| --- | --- | --- | --- | --- |
| **Study 3.4** | Colab Tesla T4 GPU (`shared` mode, `XLA_PYTHON_CLIENT_PREALLOCATE=false`) | `JAX 0.11.1` (`float64`) | `1,079.55 s` | Module 3A (`38` unrounded cases incl. stiff-refined & loop-saturated): **`4.00e-13`** rel; `T37`/`T38` fast ODE: **`2.84e-14`** abs (pinned bisection **`2.91e-09`**); `T39` 4 worlds: **`2.91e-09`** abs; ovine 3-law hemolysis: **`1.67e-16`** rel; Module 3C 3 policies: **`2.65e-14`** rel |
| **Study 3.2** | Colab Dedicated `HIGH_RAM` CPU (`8` cores, native AVX-512 `float64`) | `JAX 0.12.2`, `NumPyro 0.23.0` (`float64`) | `2,080.57 s` | `T38` fast ODE: **`2.84e-14`** abs (pinned **`2.91e-09`**); `T39` continuous plateau: **`2.91e-09`** abs; `@jax.custom_vjp` gradient vs. central FD: **`2.06e-09`** rel; post-settle washout check: `max_z = 0.4685` |

*Execution notes:* Because the account's single Colab Pro T4 GPU VM was held exclusively by an unrelated sibling project (`bioprint-v028`) beyond our `1,800 s` queue timeout and Colab Pro refused a second dedicated GPU assignment (`HTTP 412`), Study 3.2 ran on a dedicated Colab `HIGH_RAM` CPU VM (where the pilot-timed budget governor selected the `fallback_60k_draws` tier: `4` chains × `500` warmup + `1,500` post-warmup draws = `60,000` `float64` draws across `10` cells), and Study 3.4 ran on the T4 GPU in low-VRAM `shared` mode (`< 250 MiB` peak VRAM out of `7,172 MiB` free headroom). Every exported witness passes `< 1e-9` pure-stdlib recomputation parity locally.

---

## 3. Study 3.4A — Global `100,000`-Design Module 3A Pareto & Infeasibility Wall (`human_fetal_hbf`)

Stratified scrambled Sobol sampling (`25,000` designs/cohort = `12,500` hollow-fiber PMP + `12,500` microfluidic PDMS; seed `20261229`) across the 8D box (`exchange_area_m2 in [0.02, 0.35]`, `hydraulic_diameter_um in [100, 550]`, `blood_path_length_mm in [18, 80]`, `membrane_thickness_um in [25, 140]`, `arterial_cannula_id_mm in [0.65, 1.45]`, `venous_cannula_id_mm in [0.95, 2.00]`, `cannula_length_mm in [20, 55]`, `sweep_ratio in [0.5, 6.0]`) evaluated strictly under `BLOOD_PROFILES["human_fetal_hbf"]`:

| Cohort | Flow (`mL/min`) | Exact 4D Pareto Count | `E1_relaxed` Joint Feasible | `E1` Periviable (`ID <= 0.90 mm`) | `E2_periviable_tight` Joint Feasible (`PMP / PDMS`) | `E2` Periviable (`ID <= 0.90 mm`) | `E3_ultra_tight` Joint Feasible | Giersiepen 240-min Loop Saturated |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `24wk_VAA` | `66.6` | `233` | `4,010` (`16.04%`) | **`278 / 7,814`** (`3.56%`) | **`479`** (`58 / 421`) | `0 / 7,814` | `37` | `0` |
| `24wk_VA` | `66.6` | `218` | `2,475` (`9.90%`) | **`0 / 7,813`** (`0.00%`) | **`166`** (`18 / 148`) | `0 / 7,813` | `5` | `3` |
| `28wk_VAA` | `110.4` | `259` | `2,218` (`8.87%`) | **`1 / 7,812`** (`0.01%`) | **`89`** (`10 / 79`) | `0 / 7,812` | `1` | `14` |
| `28wk_VA` | `110.4` | `249` | `746` (`2.98%`) | **`0 / 7,812`** (`0.00%`) | **`2`** (`2 / 0`) | `0 / 7,812` | `0` | **`1,260`** (`5.04%`) |

*(All `E1`/`E2`/`E3` bounds are explicitly labeled exploratory engineering envelopes, **not** clinical setpoints: `E1`: prime `<= 35 mL`, `ΔP <= 60 mmHg`, `O2 >= 5.0`, `CO2 >= 4.0 mL/min`, `NIH_Zhang <= 0.10 g/100 L`; `E2`: `<= 20 mL`, `<= 35 mmHg`, `>= 6.0`, `>= 5.0`, `<= 0.05`; `E3`: `<= 14 mL`, `<= 25 mmHg`, `>= 6.5`, `>= 5.5`, `<= 0.02`.)*

Key findings (all `24/24` exported Pareto and boundary witnesses verified locally against pure-stdlib `ap_oxygenator_hydraulics.py` to `< 1e-9`):
- **Periviable `<= 0.90 mm` Cannula Cliff (`VA` vs. `VAA`):** Near `Naseh 2026` `536 g` isometric cannula scaling (`0.869 mm`), single-artery `VA` hits **`0` feasible designs even under relaxed `E1`** at both `24-wk` (`0 / 7,813`) and `28-wk` (`0 / 7,812`), whereas dual-arterial `VAA` preserves **`278 / 7,814` (`3.56%`)** feasible `24-wk` `E1` designs. Under tighter `E2`, zero designs in the 8D box pass at `<= 0.90 mm` in any cohort, exposing the joint `ΔP`-vs-priming-vs-CO2 wall.
- **Dual-Arterial `VAA` Volume Advantage & Hemolysis Suppression:** At `28-wk` `E2`, `VAA` yields **`44.5×`** more jointly feasible designs than `VA` (`89` vs. `2`) and cuts Giersiepen 240-min loop-hemolysis saturation **`90×`** (`1,260` in `28wk_VA` vs. `14` in `28wk_VAA`), driven by halving per-artery volumetric flow (`d^-4` viscous drop and `d^-3` wall shear).
- **Membrane Material Bottleneck (`CO2` + Prime):** Inside `E2`, microfluidic PDMS accounts for **`87.9%`** of feasible `24wk_VAA` (`421 / 479`) and **`88.8%`** of feasible `28wk_VAA` (`79 / 89`) designs because `total_delta_p` (`11.6%` `24wk_VA`, `0.25%` `28wk_VA`) and `co2_removal` (`23.9%` `24wk`, `33.7%` `28wk`) are the binding bottlenecks.

---

## 4. Study 3.4B — `100,000`-Scenario Module 3C Adversarial Landscape & `10,000`-Replicate AR(1) Sweep (Synthetic `Ovis aries`)

Strictly separated from Study 3.4A (`cross_species_pooling: false`), Study 3.4B swept `80,000` `T38` fault/bias scenarios and `20,000` `T39` handoff scenarios across `open_loop_baseline`, `reactive_bulk_pi`, and diagnostic-only `oracle_reference_bound` (`oracle_ground_truth_available_in_deployment: false`), plus a `10,000`-replicate AR(1) persistence sweep (`attack_flow_bias = +0.15 mL/s` at `t = 10.0 s`, `dt = 2.5 s`):

- **`T38` `80,000`-Scenario Landscape:** Unguarded `reactive_bulk_pi` incurs severe pump windup, cerebral steal, and hemolysis (`median cost = 72.32`, `p95 cost = 683.38`, `p95 Giersiepen HI = 0.0679`, `mean min cerebral DO2 = 0.01379 mL/s`) versus `oracle_reference_bound` (`median = 6.10`, `p95 = 62.59`, `p95 HI = 0.00574`, `0.01534 mL/s`) and `open_loop_baseline` (`median = 5.01`, `p95 = 10.33`, `p95 HI = 4.41e-6`, `0.01549 mL/s`), with `0` terminal collapses inside the Sobol box.
- **`T39` `20,000`-Scenario Handoff Landscape:** `overshoot_settle` is consistently the harshest handoff world (`reactive_bulk_pi` median `259.28`, `p95 = 1,165.63`; `oracle_reference_bound` `p95 = 164.93`), followed by `abrupt_change` (`824.58`), `staged_change` (`724.02`), and `late_change` (`432.51`).
- **`10,000`-Replicate AR(1) `k = 2` vs. `k = 3` Persistence Sweep:**
  - At `1.8σ` (`calibrated_1p8_sigma`), raising AR(1) correlation `rho` from `0.00 -> 0.80` pushes `k = 2` null false alarms from `19.09% -> 35.12%`, whereas `k = 3` cuts null false alarms by **`85.9%`** at `rho = 0.00` (`2.69%` vs. `19.09%`), **`45.3%`** at `rho = 0.80` (`19.20%` vs. `35.12%`), and **`25.2%`** at `rho = 0.95` (`21.07%` vs. `28.17%`), while preserving `90.65%–99.53%` post-onset attack detection across `rho in [0.0, 0.95]`.
  - At Module 3C's frozen `--scenario-config` replay threshold `3.0σ` (`replay_default_3p0_sigma`), `k = 3` holds null false alarms to `0.00%` (`rho = 0.00`) through `0.78%` (`rho = 0.95`) with `92.37%–99.01%` post-onset detection (`5.60–6.71 s` mean delay).

---

## 5. Study 3.2 — `60,000`-Draw Bayesian `NumPyro` NUTS Identifiability Audit (Synthetic `Ovis aries`)

Using deterministic CRN Gaussian synthetic observations (`study_seed = 20261231`, persisted in `study_3_2_nuts_identifiability_summary.json` so every local test recomputes exact Gaussian log-likelihoods to `< 1e-9`), all `10/10` multi-chain `float64` NUTS cells converged with **`0` divergences** and **`max R-hat <= 1.006`** (`min BFMI >= 0.65`):

| Cell | Regime / Condition | `div` | `max R-hat` | Spearman `corr(f_shunt, fouling)` | Key Posterior Contraction (`1 - post_sd / prior_sd`) & Coverage |
| --- | --- | --- | --- | --- | --- |
| `1` | `t38_nominal_bulk_only` | `0` | `1.001` | **`+0.999`** | `delta_r_u` `0.97`; `f_shunt` `0.16`, `fouling` `0.25` (global nonlinear banana ridge); **`r_cer_share` `0.00` (prior-identical)** |
| `2` | `t38_nominal_bulk_plus_regional_do2` | `0` | `1.001` | **`+0.999`** | Unlocks `r_cer_share` (`0.97`, `0.3493 ± 0.0047`), while `f_shunt`/`fouling` ridge stays `0.999` confounded |
| `3` | `t38_nominal_bulk_plus_pre_remixing` | `0` | `1.001` | **`+0.716`** | Shatters `f_shunt`/`fouling` ridge (`0.95`/`0.96`), while `r_cer_share` stays unobservable (`-0.03`) |
| `4` | `t38_nominal_full_combined` | `0` | `1.001` | `+0.714` | All `4/4` parameters contract `0.95–0.97`, `4/4` true values inside 90% CI; posterior SDs match local FIM CRLB |
| `5` | `t38_nominal_full_combined_50pct_dropout` | `0` | `1.002` | `+0.728` | All `4/4` true values inside 90% CI with `~1.4–1.5×` wider posterior SDs |
| `6` | `t38_nominal_full_combined_unmodeled_flow_drift` | `0` | `1.001` | `+0.695` | **False reassurance:** `+0.10 mL/s` flow bias (`t >= 15 s`) keeps `0.96–0.97` contraction yet shifts `delta_r_u` by **`-1.115 mmHg·s/mL`** (`2.955 -> 1.840 ± 0.140`, **`0/4` true values in 90% CI**) |
| `7` | `t38_severe_fault_bulk_only` | `0` | `1.006` | **`+0.998`** | Severe fault (`[0.45, 0.50, 0.45, 8.0]`) preserves global `0.998` ridge and `0.00` `r_cer_share` contraction |
| `8` | `t38_severe_fault_full_combined` | `0` | `1.000` | `+0.605` | All `4/4` contract `0.95–0.97` and recover severe fault truth (`4/4` in 90% CI) |
| `9` | `t39_overshoot_post_settle_only` (`t in [38, 60] s`; `10` knots) | `0` | `1.001` | `+0.670` | **`peak_overshoot_extra_ru` contraction = `0.0376` (`3.8%`)** (`4.72 ± 2.78`, flat prior washout) |
| `10` | `t39_overshoot_full_window` (`t in (0, 60] s`; `25` knots) | `0` | `1.002` | `+0.613` | **`peak_overshoot_extra_ru` contraction = `0.9325` (`93.2%`)** (`5.995 ± 0.195` vs. true `6.000`) |

All `8/8` exported forward/log-likelihood witnesses and local FIM CRLBs match pure-stdlib `_t37_t38_adapter.py` and `causal_state_estimation.py` to `< 1e-9` locally.

---

## 6. Six Pure-Stdlib Replayed `--scenario-config` Counterexamples (`examples/colab_counterexamples/`)

Every shortlisted GPU candidate was re-evaluated locally through exact pure-stdlib Module 3C online-EKF + failover replay (`closed_loop_ap_control.py`):

| File | Mined From | Key Pure-Stdlib Module 3C Replay Result |
| --- | --- | --- |
| [01_high_shunt_fouling_cerebral_steal_wall.json](../examples/colab_counterexamples/01_high_shunt_fouling_cerebral_steal_wall.json) | Study 3.4B | Severe 4-fault (`[0.6412, 0.4848, 0.2988, 19.5337]`): `reactive_bulk_pi` cost **`684.60`** vs. `open_loop` `3.110`, `supervisory_bulk_only` `3.015`, `supervisory_full_combined` **`2.942`**, `failover_guarded` **`2.957`** (`0` false trips). |
| [02_stealth_flow_bias_reactive_pi_collapse.json](../examples/colab_counterexamples/02_stealth_flow_bias_reactive_pi_collapse.json) | Study 3.4B | Sustained bias (`po2 +5.432`, `qu -0.2993`, onset `7.5 s`): `reactive_bulk_pi` cost **`2,562.43`**, unguarded `supervisory_full` `58.48` vs. `failover_guarded` **`12.95`** (trips cleanly at `12.5 s`, **`198×`** lower cost than reactive PI). Replayed end-to-end in CI (`CI_WAVE_F_SMOKE_OK`). |
| [03_high_rho_ar1_failover_stress.json](../examples/colab_counterexamples/03_high_rho_ar1_failover_stress.json) | Study 3.4B | High AR(1) correlation (`ar1_rho = 0.938`, `confirm_samples = 3`, onset `5.0 s`): `reactive_bulk_pi` cost **`1,966.30`**, unguarded `supervisory_full` `65.96` vs. `failover_guarded` **`11.29`** (trips cleanly at `10.0 s`). |
| [04_t39_overshoot_with_sensor_bias.json](../examples/colab_counterexamples/04_t39_overshoot_with_sensor_bias.json) | Study 3.4B | `T39` `overshoot_settle` + concurrent bias (onset `12.5 s`): `reactive_bulk_pi` cost **`2,033.98`**, unguarded `supervisory_full` `32.08` vs. `failover_guarded` **`8.03`** (trips cleanly at `17.5 s`). |
| [05_bulk_only_shunt_fouling_ridge_twin_a.json](../examples/colab_counterexamples/05_bulk_only_shunt_fouling_ridge_twin_a.json) | Study 3.2 | Low-`f_shunt` / low-`r_cer_share` draw (`[0.1008, 0.6429, 0.2026, 2.9543]`): `min_cerebral_do2 = 0.00628 mL/s` (`0.00654` at `dt=2.5s`), `supervisory_full` cost **`5.090`**. |
| [06_bulk_only_shunt_fouling_ridge_twin_b.json](../examples/colab_counterexamples/06_bulk_only_shunt_fouling_ridge_twin_b.json) | Study 3.2 | Opposite-end `bulk_only` ridge draw (`[0.5711, 1.3678, 0.7482, 2.9019]`): **`|Δ log L_bulk| = 0.719 nats`** vs. **`|Δ log L_full| = 5,225.1 nats`**, **`3.69×` higher `min_cerebral_do2`** (`0.02315 mL/s`), `2.09×` lower `effective_exchange_umbilical`, `supervisory_full` cost **`7.835`**. |

---

## 7. Limitations, Attribution & Non-Clinical Boundary

- **Scope & modeling limitations:** Study 3.4A uses 1D lumped laminar hydraulics and Hill+Bohr / Davenport+Haldane axial RK4 transport (`human_fetal_hbf`, no 3D CFD recirculation or thrombosis dynamics); `n_per_cohort = 25,000` (`12,500` per membrane) is not a power of `2` (SciPy Sobol balance warning logged, with negligible impact at `N = 100,000` and exact witness verification). Studies 3.4B and 3.2 evaluate the explicitly synthetic dimensional `Ovis aries` `T37`/`T38`/`T39` fixture (invented numerical-conditioning parameters, not physiological calibration). Study 3.2 used the `fallback_60k_draws` tier (`60,000` post-warmup draws across `10` cells) rather than `100,000` draws under the pilot budget governor on Colab `HIGH_RAM` CPU, and records `numpyro.diagnostics.summary`'s split-chain `n_eff` (`>= 1,381` across all `10` cells) under `ess_bulk` without separate rank-normalized `ess_tail` (mitigated empirically by `0` divergences, `max R-hat <= 1.006`, and `min BFMI >= 0.65` across all `10` cells).
- **Software & primary research credits:** External compute harnesses use open-source **JAX** (Bradbury et al., Apache-2.0) and **NumPyro** (Phan et al. 2019, Apache-2.0) strictly outside `src/wombmodels/`. Model anchors and dimensional bounds credit the underlying primary authors: **Giersiepen et al. (1990)**, **Heuser & Opitz (1980)**, **Zhang et al. (2011)**, **Hoyos Banchon et al. (2025)** (`PMC12583208`), **Naseh et al. (2026)** (`PMC13221281`), **Schubert et al. (2026)** (`PMC13672049`), **Cao et al. (2025)** (`PMC12137034`), **Castaldi et al. (2025)** (`PMC12696492`), and **Kosaka et al. (2025)** (`PMC13608272`).
- **No gates advanced:** Passing Stage 0 parity, global Pareto sweeps, MCMC posteriors, and pure-stdlib counterexample replays establish mathematical/software properties of the benchmark models only — never biological validation, physiological calibration, clinical setpoints, device approval, or procurement authorization (`0` gates moved; see [FRONTIER_VS_ESTABLISHED.md](FRONTIER_VS_ESTABLISHED.md) and [EVIDENCE.md](../EVIDENCE.md)).
