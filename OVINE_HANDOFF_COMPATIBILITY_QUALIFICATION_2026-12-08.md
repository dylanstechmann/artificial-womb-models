# Synthetic Dimensional Ovine Support-Change Handoff Compatibility Counterexample Qualification (T39 / D28, 2026-12-08)

**Status:** AI-assisted software qualification record for a personal hobby and learning project; not independently reviewed, not biological data, not physiological calibration, not priced hardware guidance, and not a clinical or device setpoint.  
**Decision & roadmap anchor:** Decision **D28** / Task **T39** (`domain: software`, `gate_id: G3`, `uncertainty_id: U05`, `depends_on: ["T37", "T38"]`). Imports pinned `src/wombmodels/ovine_support_extensions.py` (`T37`) and `src/wombmodels/ovine_partial_support.py` (`T36`) strictly read-only (`0` edits to all four T36 files and all four T37 files) and preserves the four `T38` files (including `src/wombmodels/ovine_observability.py`) read-only byte-identical without importing `T38`.

**Capability boundary:** Every dimensional parameter, resistance, increment, sub-window count, tolerance, initial gas content and trajectory output in `examples/ovine_handoff_compatibility_fixture.json` is invented for numerical conditioning and structural handoff analysis only. Passing strict verification, exact-byte replay and multi-series offline 3D visualization establishes deterministic software execution only — zero biological or clinical gates (`G1`–`G8`) advance.

---

## 1. Scientific & Modeling Question

`T37` (`ovine-support-extensions-model`) added a dimensional synthetic `Ovis aries` model with event-split umbilical resistance clamping `R_u(t)`. `T38` (`ovine-observability-model`) proved that a settled bulk state cannot separate internal redistribution from bypass shunting versus membrane fouling.

**T39** asks a different, Roadmap `U05` / `G3` question: can a *settled post-handoff state* verify that a **compatible support change** (same unit, same final `R_u`, same final state) was reached **compatibly**? Four worlds traverse the same change window to the identical final `R_u`; only the transient path differs:

1. **`staged_change`** — the increment is applied in four equal sub-windows (reference).
2. **`abrupt_change`** — the full increment is applied immediately at window start.
3. **`late_change`** — the increment is deferred to window end.
4. **`overshoot_settle`** — 1.5x the increment is applied and the excess released at window end.

Phase 2 integrates every world across the full post-settle interval `[settle_time_s, duration_s]` (`[38.0, 60.0] s`, genuinely RK4-integrating `[38.0, 40.5] s` and concatenating `post_settle["rows"][1:]` so `t = 38.0 s` appears once under `phase == "handoff"` with zero frozen-clock seam) starting from the deep-copied phase-1 final state of `staged_change` at the pinned final `R_u`. Only `staged_change` is end-to-end continuous across the `t = 38.0 s` seam (`end_to_end_continuous_trajectory = True`, exact `0.0` `phase_seam_projection_delta`); counterfactual worlds explicitly disclose their signed `phase_seam_projection_delta` across all 6 primary ODE state variables (`arterial_volume_mL`, `venous_volume_mL`, `arterial_o2_inventory_mL`, `venous_o2_inventory_mL`, `arterial_co2_inventory_mL`, `venous_co2_inventory_mL`). Post-settle bulk channels are therefore exact IEEE 754 binary64 `0.0` differences; only handoff-phase transient-cost metrics can distinguish the worlds. Phase-2 conservation ledger rows record rebased within-phase drift (`<= 1.99e-13 mL`).

*(Conceptual literature motivation only — no parameter fitting: `Minns et al. (2026, PMC13669406)` and `Morrison et al. (2026, PMC13252918)` motivate support-change transients and handoff loss tracking.)*

---

## 2. Four Worlds, Pinned Schedule & Exact Settled Identity

Base T37 configuration: `duration_s = 60.0`, `output_step_s = 2.5`, `substeps_per_output = 4`, base `R_u = 10.0 mmHg*s/mL`, `resistance_perturbation.delta = 0.0`, `fetal_shunt.shunt_fraction = 0.0`. Change window `[15.0, 35.0) s`, increment `+12.0 mmHg*s/mL`, `staged_substeps = 4`, settle `38.0 s`, post-settle seed world `staged_change`. Final `R_u = 22.0 mmHg*s/mL` for every world.

| World | `R_u(t)` inside `[15, 35)` | Max `R_u` (mmHg*s/mL) | Final `R_u` (mmHg*s/mL) | Settle pressure (mmHg) | End-to-end continuous | Final row identical | Max conservation drift (mL) |
| --- | --- | ---: | ---: | ---: | :---: | :---: | ---: |
| `staged_change` | one quarter-increment per 5 s sub-window | `22.0` | `22.0` | `31.461195` | `True` | `True` | `1.989520e-13` |
| `abrupt_change` | full increment at `t = 15` | `22.0` | `22.0` | `31.475637` | `False` | `True` | `1.989520e-13` |
| `late_change` | base until `t = 35` | `22.0` | `22.0` | `30.986084` | `False` | `True` | `1.989520e-13` |
| `overshoot_settle` | 1.5x increment, released at `t = 35` | `28.0` | `22.0` | `31.582652` | `False` | `True` | `1.989520e-13` |

All `6` world pairs have **exact `0.0` post-settle bulk maximum absolute difference** across the `30` bulk/circuit-boundary channels, and every world's final trajectory row is bit-identical across all `56` numeric trajectory columns. A settled observer sees one state.

### Common-Seed Seam Projection Disclosure (`t = 38.0 s`)

| World | `ΔVa` (mL) | `ΔVv` (mL) | `ΔO2_a` (mL) | `ΔO2_v` (mL) | `ΔCO2_a` (mL) | `ΔCO2_v` (mL) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `staged_change` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` | `0.0` |
| `abrupt_change` | `-1.452142e-02` | `1.452142e-02` | `-4.272418e-03` | `4.315112e-03` | `-2.754550e-04` | `2.551279e-04` |
| `late_change` | `4.776941e-01` | `-4.776941e-01` | `2.281071e-02` | `-2.287452e-02` | `7.042108e-02` | `-7.039026e-02` |
| `overshoot_settle` | `-1.221296e-01` | `1.221296e-01` | `-1.013611e-02` | `1.020104e-02` | `-1.576093e-02` | `1.572994e-02` |

---

## 3. Handoff Metrics, Tolerances & Verdicts

Tolerances: peak pressure excess `0.1 mmHg`, minimum effective-exchange deficit `0.03 mL/s`, cumulative cerebral DO2 deficit `0.02 mL`. Separation threshold `1e-6`. Handoff metrics use phase-1 integration only, with `cumulative_cerebral_do2_mL` accumulated via fourth-order (`O(h^4)`) RK4 substep quadrature (`substep * (d1 + 2*d2 + 2*d3 + d4) / 6`, verified via step-halving across `substeps = 2, 4, 8`).

| World | Peak pressure (mmHg) | Min effective exchange (mL/s) | Cumulative cerebral DO2 (mL) | Peak excess (mmHg) | Exchange deficit (mL/s) | DO2 deficit (mL) | Within tolerance | Violated |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | --- |
| `staged_change` | `31.461195` | `0.522584` | `0.432654` | `0.0` | `0.0` | `0.0` | `True` | none |
| `abrupt_change` | `31.475637` | `0.454545` | `0.452481` | `1.444171e-02` | `6.803886e-02` | `-1.982734e-02` | `False` | exchange |
| `late_change` | `30.986084` | `0.454545` | `0.384335` | `-4.751108e-01` | `6.803886e-02` | `4.831872e-02` | `False` | exchange, DO2 |
| `overshoot_settle` | `31.797322` | `0.357143` | `0.467010` | `3.361269e-01` | `1.654415e-01` | `-3.435647e-02` | `False` | peak, exchange |

`counterexample_verified = True`: all six post-settle bulk diffs are exactly `0.0`; every final row is bit-identical; `staged_change` is within every tolerance; `abrupt_change`, `late_change` and `overshoot_settle` each violate at least one tolerance; and at least one handoff metric separates every non-reference world from the reference.

Interpretation boundaries: `abrupt_change` raises peak pressure marginally and depresses exchange sharply; `late_change` runs the window at low resistance (losing cumulative cerebral DO2) and then suffers a sharp exchange dip (`6.803886e-02 mL/s` deficit) when the full increment lands at `t = 35 s`; `overshoot_settle` carries the largest pressure peak and the deepest exchange deficit and then relaxes to the same settle pressure. All three differ from `staged_change` by more than `1e-6` on at least one handoff metric despite identical settled bulk state.

---

## 4. Pairwise Handoff Separation (All 6 Pairs)

| World A | World B | Handoff bulk max diff | Regional DO2 max diff | Pre-remixing max diff | Post-settle bulk max diff |
| --- | --- | ---: | ---: | ---: | ---: |
| `staged_change` | `abrupt_change` | `9.000000e+00` | `1.251771e-01` | `5.185015e-01` | `0.0` |
| `staged_change` | `late_change` | `1.200000e+01` | `2.387407e-01` | `5.463252e-01` | `0.0` |
| `staged_change` | `overshoot_settle` | `1.500000e+01` | `1.674691e-01` | `8.641691e-01` | `0.0` |
| `abrupt_change` | `late_change` | `1.200000e+01` | `2.459959e-01` | `6.913353e-01` | `0.0` |
| `abrupt_change` | `overshoot_settle` | `6.000000e+00` | `5.375868e-02` | `3.456676e-01` | `0.0` |
| `late_change` | `overshoot_settle` | `1.800000e+01` | `2.997545e-01` | `1.037003e+00` | `0.0` |

All six pairs are separated by bulk, regional DO2 and pre-remixing exchange channels during the handoff, and none is separated after settle on bulk channels alone.

---

## 5. Artifact Inventory, Exact Replay & Multi-Series Dimensional 3D Viewer

- **CLI command:** `wombmodels ovine-handoff-compatibility-model --config examples/ovine_handoff_compatibility_fixture.json --out <new-dir>`
- **Bundle kind:** `dimensional_ovine_handoff_compatibility` (registered in `KNOWN_BUNDLE_KINDS`, `DIMENSIONAL_BUNDLE_KINDS`, `DIMENSIONAL_SOURCE_KINDS`, and `RERUN_ENTRY_POINTS` as `ovine-handoff-compatibility/1`; disjoint from `DIMENSIONLESS_BUNDLE_KINDS` and `SOURCE_KINDS`).
- **Emitted outputs (`11` receipt-declared files + `receipt.json`):** `input_config.json`, `trajectory_staged_change.csv`, `trajectory_abrupt_change.csv`, `trajectory_late_change.csv`, `trajectory_overshoot_settle.csv` (each carrying T37's exact `56` mapped `DIMENSIONAL_AXIS_UNITS` columns plus the non-axis text column `phase` with values `handoff`/`post_settle`), `handoff_metrics.csv`, `pairwise_handoff_separation.csv`, `unpriced_handoff_channels.csv` (`price: null`, `procurement_authorized: False`, `clinical_setpoints: False`), `ovine_handoff_compatibility_report.json`, `REPORT.md`, and `reproduction_plan.json`.
- **Multi-series dimensional 3D viewer:** `wombmodels visualize-twin --bundle <t39-bundle> --out <view-dir>` publishes `dimensional_twin_3d_visualization` with all `4` world traces and default unit-labeled axes `("time_s", "arterial_pressure_mmHg", "cerebral_do2_mL_per_s")`; the `phase` text column is permitted and validated exclusively on `dimensional_ovine_handoff_compatibility` (strictly monotonic `handoff` -> `post_settle`, both non-empty, excluded from axes; rejected as an unmapped column on `T36`/`T37`/`T38`). All `17` legacy dimensionless visualization kinds and the `T36`/`T37`/`T38` dimensional visualizations stay byte-identical to `main`.
- **Exact replay & verification:** covered in `tests/test_ovine_handoff_compatibility.py` (`33` focused tests) across fresh and relocated `rerun-bundle` (`ovine-handoff-compatibility/1` -> `reproduced_exact`), strict verification, fail-closed config/tamper guards, failed-counterexample `dimensional_software_checks_failed` qualification status, rebased conservation drift (`<= 1.99e-13 mL`), continuous `[38.0, 40.5] s` Phase-2 integration, explicit `phase_seam_projection_delta` disclosure, fourth-order (`O(h^4)`) RK4 `cumulative_cerebral_do2_mL` step-halving convergence, right-continuous `EPSILON_S` schedule boundaries with near-knot snapping and strict Phase-2 monotonicity, and multi-series viewer rendering.

## 6. Explicit Limits

1. All parameters, units, schedules, tolerances and states are invented for software conditioning and structural handoff proofs only — not calibrated ovine physiology or human-gestation predictions.
2. Every entry in `unpriced_handoff_channels.csv` carries `price: null`, `procurement_authorized: False` and `clinical_setpoints: False`; no hardware procurement or vendor specification is authorized.
3. Post-settle binary64 identity is a construction: every world is continued from the same deep-copied `staged_change` state at the same pinned final resistance. Real handoffs retain device and organ memories not modeled here.
4. The `phase` column is bookkeeping only and is not a dimensional axis; wall-clock seconds are not gestational time.
5. Zero biological or clinical gates (`G1`–`G8`) advance.
