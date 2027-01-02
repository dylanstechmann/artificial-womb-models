# Non-Biological Benchtop Mock-Circulation-Loop (MCL) Test-Rig & Metrology Specification

Status: Open vendor-neutral engineering specification (Wave I / Module 3D, Decision D29)
Framing: Personal hobby and learning open research project with visible AI-assisted development; no human scientific, metrology, or clinical review is recorded.

> **Non-Clinical & Non-Procurement Guardrails:**
> - `scope`: `non_biological_benchtop_mock_loop` (deionized water & 38 wt% aqueous glycerol blood-analog only; `Hb = 0.0 g/dL`, `Hct = 0.0%`).
> - `biological_measurements`: `false` — zero blood, zero animals, zero human tissue, zero embryos.
> - `clinical_setpoints`: `false` — all flow, pressure, gas, and temperature targets are arbitrary non-biological benchtop test points for hydraulic/metrology validation.
> - `procurement_authorized`: `false`, `all_prices_null`: `true`, `price_totals_computed`: `false` — zero vendor recommendations, zero quotes, zero monetary sums.
> - `biological_gates_advanced`: `0` — passing all six benchtop experiments (`E1`–`E6`) qualifies engineering metrology, observer calibration, and continuity software (`M14`/`M15`/`M16`/`M22`) only; biological/clinical gates (`G1`–`G8`) remain completely untouched.

---

## 1. Purpose: Closing the Computer <-> Bench Loop (`M14`/`M15`/`M16`/`M22`/`U13`)

Modules 3A (`ap_oxygenator_hydraulics.py`), 3B (`causal_state_estimation.py`), and 3C (`closed_loop_ap_control.py`) establish deterministic software proofs for laminar `VA`/`VAA` `d^-4` hydraulics, `NTU-epsilon` gas exchange, 4-regime Fisher Information Matrix (`FIM`) rank progression (`2 -> 3/3 -> 4`), `T39` handoff transient separation, and AR(1) post-alarm failover.

This specification defines a zero-biology desktop mock-circulation loop (MCL) whose logged CSV telemetry feeds directly into `run_benchtop_mcl_audit` (`src/wombmodels/benchmarks/mcl_benchtop_audit.py`), replacing synthetic noise/lag assumptions (`OVINE_OBS_SIGMAS`) with empirical benchtop sensor noise, lag-1 autocorrelation (`rho_hat`), zero-drift, probe time constants (`tau_sensor`), and physical `M22` prediction-vs-measurement residuals.

---

## 2. Non-Biological Working Fluids (`MCL_FLUID_PROFILES`)

Every working fluid is Newtonian, non-biological, and carries `Hb = 0.0 g/dL` so O2/CO2 transport obeys exact linear Henry's law without biological hemoglobin buffering:

| `fluid_id` | Composition | `T_ref` (`C`) | Density `rho` (`kg/m^3`) | Viscosity `mu` (`Pa*s`) | `alpha_O2` (`mL/dL/mmHg`) | `alpha_CO2` (`mL/dL/mmHg`) | Primary Bench Role |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| `water_20c` | Deionized water | `20.0` | `998.2` | `0.001002` | `0.00414` | `0.11570` | Ambient leak, gravimetric flow & Henry-law baseline |
| `water_37c` | Deionized water | `37.0` | `993.3` | `0.000691` | `0.00315` | `0.07250` | Heated gas-transfer & low-viscosity comparator |
| `glycerol_38pct_25c` | 38 wt% aqueous glycerol | `25.0` | `1092.0` | `0.003040` | `0.00285` | `0.06800` | Ambient blood-analog viscosity (~3 cP) laminar hydraulics |
| `glycerol_38pct_37c` | 38 wt% aqueous glycerol | `37.0` | `1085.0` | `0.002150` | `0.00235` | `0.04950` | Heated blood-analog + thermal viscosity sensitivity (`M15`) |

*Physical references:* NIST/IAPWS water properties; Cheng (2008, *Ind Eng Chem Res* 47:3285–3288) aqueous glycerol viscosity/density; Sander (2015, *Atmos Chem Phys* 15:4399–4981) Henry's-law O2/CO2 solubilities.

---

## 3. Disaggregated Phantom Topology & Unpriced Metrology Contract (`M14`)

The companion schematic [benchtop_mcl_phantom_v1.json](../config/schematics/benchtop_mcl_phantom_v1.json) disaggregates the lumped `inline_sensors` block of earlier `v2`/`v3` schematics into **six distinct sensor ports** required for full `4/4` FIM observability (`T38`/`Module 3B`) and `T29` common-cause/actuator isolation:

| Schematic Port ID | CSV Channel(s) | Unit | Target Max 1-Sigma Noise Floor | Min Cadence | Max Probe `tau_90` | Traceable Reference (`M14`) | Price |
| --- | --- | --- | ---: | ---: | ---: | --- | --- |
| `sensor_bulk_p_q` | `p_art_mmHg`, `p_ven_mmHg`, `q_loop_mL_per_s` | `mmHg`, `mL/s` | `0.25 mmHg` / `0.025 mL/s` | `>= 1 Hz` | `<= 0.5 s` | Deadweight / hydrostatic column + timed gravimetric catch | `null` |
| `sensor_secondary` | `q_loop_secondary_mL_per_s`, `po2_out_secondary_mmHg` | `mL/s`, `mmHg` | `0.025 mL/s` / `0.80 mmHg` | `>= 1 Hz` | `<= 10 s` | Independent transducer on separate power/ADC reference | `null` |
| `sensor_branch_q` | `q_branch1_mL_per_s`, `q_branch2_mL_per_s` | `mL/s` | `0.020 mL/s` | `>= 1 Hz` | `<= 0.5 s` | Timed gravimetric calibration per branch | `null` |
| `sensor_pre_remix` | `q_eff_mL_per_s`, `po2_eff_mmHg` | `mL/s`, `mmHg` | `0.020 mL/s` / `0.80 mmHg` | `>= 1 Hz` | `<= 10 s` | Downstream of membrane exchanger, upstream of shunt remix tee | `null` |
| `sensor_temp_gas` | `temp_c`, `po2_in_mmHg`, `po2_out_mmHg`, `pco2_in_mmHg`, `pco2_out_mmHg`, `sweep_flow_mL_min` | `C`, `mmHg`, `mL/min` | `0.05 C` / `0.80 mmHg` | `>= 0.5 Hz` | `<= 15 s` | Certified 2-point gas span (0% N2 + certified O2/CO2) & RTD ref | `null` |
| `actuator_meter` | `u_pump_cmd_mmHg`, `u_pump_metered_mmHg` | `mmHg` | `0.15 mmHg` | `>= 1 Hz` | `<= 0.2 s` | Independent differential head / tachometer calibration (`T29`) | `null` |

*Audit isolation invariant:* `m22_bench_audit` consumes logged CSV + calibration JSON strictly offline and has **zero** control edge back to `t29_failover_ctrl`, `pump_a`, `pump_b`, or `gas_blender`.

---

## 4. Benchtop DAQ CSV & Calibration JSON Interface (`M22`)

### Required CSV Columns (`benchtop-mcl-audit --mcl-csv <file.csv>`)
- `time_s`: Monotonically non-decreasing elapsed time in seconds (exact `dt == 0.0` duplicates preserved without division by zero; minimum 6 rows; max 50,000 rows and 512 columns).
- `p_art_mmHg`, `p_ven_mmHg`, `q_loop_mL_per_s`, `po2_in_mmHg`, `po2_out_mmHg`, `pco2_in_mmHg`, `pco2_out_mmHg`, `temp_c`.

### Optional Disaggregated / Failover CSV Columns
- `q_branch1_mL_per_s`, `q_branch2_mL_per_s` (enables regional-branch `FIM` separation).
- `q_eff_mL_per_s`, `po2_eff_mmHg` (enables pre-remixing shunt-vs-fouling separation).
- `q_loop_secondary_mL_per_s`, `po2_out_secondary_mmHg` (enables independent redundant disagreement scoring).
- `u_pump_cmd_mmHg`, `u_pump_metered_mmHg`, `u_gas_cmd_mmHg`, `sweep_flow_mL_min`, `phase_tag` (`baseline` rows anchor empirical `(sigma_hat, rho_hat, drift_per_min)` estimation).

### Required Calibration Record JSON (`--calibration-json <file.json>`)
Must declare `schema_version: 1`, `scope: "non_biological_benchtop_mock_loop"`, `biological_measurements: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `rig_id`, `fluid_id` (matching `MCL_FLUID_PROFILES`), `calibration_date`, `reference_standard`, and `channels.<name>.{offset, gain, uncertainty_1sigma, tau_90_s, price: null}`. Any non-null `price` anywhere in the JSON is rejected fail-closed.

---

## 5. Six Zero-Biology Benchtop Validation Experiments (`E1`–`E6`)

| Exp ID | Target Milestone & Module | Physical Benchtop Protocol (Water / 38% Glycerol Only) | Quantitative Pass Criterion in `benchtop-mcl-audit` |
| --- | --- | --- | --- |
| **E1** | `M14`/`M16`, Module 3A | Sweep laminar `Q_loop` (`20–120 mL/min`) across single-tube (`VA`) vs dual-parallel (`VAA`) micro-conduits (`ID 0.9–1.6 mm`) at `25 C` and `37 C` | Measured `VAA / VA` viscous `dP` ratio matches `0.50 +/- 0.05`; `dP(T)` tracks `mu(T)` ratio; `hydraulic_dp_rmse_mmHg <= 2.5` |
| **E2** | `M14`/`M22`, Module 3A | Sparge reservoir with N2 (`pO2_in ~ 20–40 mmHg`) and run membrane exchanger with `F_O2 = 0.40–1.00` sweep gas at `Q_g / Q_l >= 3` | Outlet `pO2_out` matches `Hb = 0` Henry `NTU-epsilon` (`henry_po2_out_rmse_mmHg <= 12.0`); liquid O2 gain balances exhaust sweep O2 loss |
| **E3** | `M14`, `T38` / Module 3B | Construct 4 physical states: (1) baseline; (2) swap twin branch pinch valves preserving `1/R_1 + 1/R_2`; (3) open needle bypass valve (`f_shunt ~ 0.3–0.5`); (4) partially clamp exchanger manifold (`fouling`) | Confirm bulk ports alone confound `(1 vs 2)` and `(3 vs 4)` while `sensor_branch_q` + `sensor_pre_remix` lift empirical EKF identification (`all_cov_psd = true`, calibrated `NIS/dof`) |
| **E4** | `M16`, `T39` / Module 3C | Drive motorized pinch valve `R_u(t)` through `staged`, `abrupt`, `late`, and `overshoot` schedules ending at the identical final valve position | Confirm identical post-settle bulk readings hide transient peak `P_art` and flow dips captured only by continuous handoff-window logging |
| **E5** | `M14`/`M22`, `T29` / Module 3D | Log 10 min quiescent `baseline` (`phase_tag = baseline`), inject a step sweep-gas change to measure `tau_po2` & `V_dead / Q`, then inject (a) single-sensor offset, (b) shared-reference bias on primary+secondary, and (c) pump head clamp offset | Empirical `(sigma_hat, rho_hat, drift)` recorded; lag-compensated EKF lowers step RMSE vs naive EKF; `T29` balance+meter detector isolates `3/3` faults with `0` false alarms |
| **E6** | `M15`, Module 3D | Trigger (a) `pump_a` trip with `pump_b` hot-standby switchover, (b) sweep-gas shutoff with backup switchover, and (c) `-10 C` thermal bath cooling | Hot-standby & backup gas strictly bound min `Q_loop` and `pO2_in`; `mu(T)`-compensated residual prevents false cannula-clotting attribution (`delta_r_error << uncompensated`) |

---

## 6. Attribution & Limitations

- Built on pure Python stdlib (`dependencies = []`) reusing audited `wombmodels.engineering` modules read-only (`ap_oxygenator_hydraulics.py`, `causal_state_estimation.py`, `closed_loop_ap_control.py`, `_t37_t38_adapter.py`) and citing NIST/IAPWS, Cheng (2008), Sander (2015), ISO 7199, and ASTM F1841 concepts.
- Non-biological Newtonian mock fluids cannot validate RBC hemolysis kinetics, thrombosis/coagulation biology, biocompatibility, placental/trophoblast endocrine signaling, or embryonic/fetal development. Every biological and clinical gate (`G1`–`G8`) stays strictly unadvanced by benchtop testing alone.
