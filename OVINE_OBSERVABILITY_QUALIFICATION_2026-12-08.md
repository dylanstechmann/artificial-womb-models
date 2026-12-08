# Synthetic Dimensional Ovine Multi-World Observability Counterexample Qualification (T38 / D27, 2026-12-08)

**Status:** AI-assisted software qualification record for a personal hobby and learning project; not independently reviewed, not biological data, not physiological calibration, not priced hardware guidance, and not a clinical or device setpoint.  
**Decision & roadmap anchor:** Decision **D27** / Task **T38** (`domain: software`, `gate_id: G3`, `uncertainty_id: U05`, `depends_on: ["T35", "T37"]`). Imports pinned `src/wombmodels/ovine_support_extensions.py` (`T37`) and `src/wombmodels/ovine_partial_support.py` (`T36`) strictly read-only (`0` edits to all four T36 files and all four T37 files).

**Capability boundary:** Every dimensional parameter, resistance, shunt fraction, transfer coefficient, initial gas content, and trajectory output in `examples/ovine_observability_fixture.json` is invented for numerical conditioning and structural channel-separation analysis only. Passing strict verification, exact-byte replay, and multi-series offline 3D visualization establishes deterministic software execution only — zero biological or clinical gates (`G1`–`G8`) advance.

---

## 1. Scientific & Modeling Question

`T35` (`shunt-redistribution-model`) proved in a dimensionless counterexample that bulk somatic mass and total receipt fail to separate vascular shunting from balanced perfusion. `T37` (`ovine-support-extensions-model`) added a dimensional synthetic `Ovis aries` model with cerebral/visceral parallel systemic branches `(R_cer, R_vis)`, event-split umbilical resistance clamping `R_u(t)`, conserved bicarbonate/buffer `CO2` partitioning, and a fetal umbilical gas-exchange bypass shunt fraction `f_shunt`.

**T38** asks whether bulk arterial/venous blood gases, pressures, flows, `pH_surrogate`, remixed umbilical circuit return contents, and net oxygenator transfer rates can separate four distinct failure/support worlds in that dimensional causal system — or whether exact IEEE 754 binary64 confounding forces two additional unpriced dimensional channel families:
1. **Regional systemic oxygen delivery (`cerebral_do2_mL_per_s`, `visceral_do2_mL_per_s`)**; and
2. **Pre-remixing oxygenator exchange state (`effective_umbilical_o2_mL_per_dL`, `effective_exchange_umbilical_mL_per_s`)**.

*(Conceptual literature motivation only — no parameter fitting: `Morrison et al. (2026, PMC13252918)` and `Minns et al. (2026, PMC13669406)` show acute in-vivo fetal-sheep redistribution/shunting shifts while bulk outputs stay preserved.)*

---

## 2. Four Matched Worlds & Exact IEEE 754 Binary64 Witnesses

All four worlds run T37's event-split fixed-step RK4 integrator (`duration_s = 60.0`, `output_step_s = 5.0`, `substeps_per_output = 4`, pinned `R_u(t)` clamping knots at `[20.0, 40.0] s` with `+5.0 mmHg*s/mL`, and zero placental metabolism `placental_o2_consumption_mL_per_s = 0.0`, `placental_co2_production_mL_per_s = 0.0`):

| World | `(R_cer, R_vis)` (`mmHg*s/mL`) | Effective `R_s` (`mmHg*s/mL`) | `f_shunt` | Oxygenator transfer scale | Max conservation residual (`mL`) |
| --- | --- | ---: | ---: | ---: | ---: |
| `nominal_support` | `(15.0, 7.5)` | `5.0` | `0.0` | `1.0×` | `4.263256e-14` |
| `isoresistance_redistribution` | `(7.5, 15.0)` | `5.0` | `0.0` | `1.0×` | `4.263256e-14` |
| `umbilical_bypass_shunt` | `(15.0, 7.5)` | `5.0` | `0.5` | `1.0×` | `5.352663e-14` |
| `oxygenator_membrane_fouling` | `(15.0, 7.5)` | `5.0` | `0.0` | `0.5×` | `5.352663e-14` |

### Why both confounded pairs are exact binary64 `0.0` witnesses

1. **`nominal_support` vs `isoresistance_redistribution`:** Swapping `(15.0, 7.5) ↔ (7.5, 15.0)` preserves parallel conductance `1/15 + 1/7.5 = 1/7.5 + 1/15 = 1/5` (`R_s = 5.0` exact) and `Q_s = math.fsum((Q_cer, Q_vis))` bit-for-bit in IEEE 754 binary64. Consequently, all `30` bulk/circuit-boundary channels and all `3` pre-remixing exchange channels have **exact `0.0` maximum absolute difference** across every sample, while cerebral/visceral flows and `DO2` invert `1:2 ↔ 2:1` (`cerebral_do2_mL_per_s` max diff `1.140608e-02 mL gas/s`, regional flow/DO2 max diff `4.034821e-01`).
2. **`umbilical_bypass_shunt` vs `oxygenator_membrane_fouling`:** Because `0.5 = 2^-1` is dyadic, multiplying transfer coefficients and caps by `0.5` (`f_shunt = 0.0`) decrements only the binary64 exponent without significand rounding and matches `exchange_scale = 1.0 - 0.5 = 0.5` (`f_shunt = 0.5`, nominal oxygenator) bit-for-bit at every RK4 substep. Consequently, all `30` bulk/circuit-boundary channels AND all `4` regional systemic flow/`DO2` channels have **exact `0.0` maximum absolute difference**, while pre-remixing exchange channels separate cleanly (`effective_umbilical_o2_mL_per_dL` max diff `4.370517e-01 mL gas/dL`; `effective_exchange_umbilical_mL_per_s` max diff `5.526116e-01 mL/s`).

---

## 3. Pairwise Observability Summary (All 6 World Pairs, Threshold `1e-6`)

| Channel family | Pairs separated | Unresolved pairs |
| --- | :---: | --- |
| Bulk & circuit-boundary channels only (`30` channels) | **4 / 6** | `(nominal_support, isoresistance_redistribution)` & `(umbilical_bypass_shunt, oxygenator_membrane_fouling)` |
| Bulk + regional `DO2` channels | **5 / 6** | `(umbilical_bypass_shunt, oxygenator_membrane_fouling)` |
| Bulk + pre-remixing exchange channels | **5 / 6** | `(nominal_support, isoresistance_redistribution)` |
| Combined regional `DO2` + pre-remixing exchange | **6 / 6** | None |

| World A | World B | Bulk max diff | Regional DO2 max diff | Pre-remixing max diff | Exact `0.0` bulk | Bulk only | +Regional | +Pre-remix | Combined |
| --- | --- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: |
| `nominal_support` | `isoresistance_redistribution` | `0.000000e+00` | `4.034821e-01` | `0.000000e+00` | `True` | `False` | `True` | `False` | `True` |
| `nominal_support` | `umbilical_bypass_shunt` | `4.384977e-01` | `7.951606e-05` | `5.526116e-01` | `False` | `True` | `True` | `True` | `True` |
| `nominal_support` | `oxygenator_membrane_fouling` | `4.384977e-01` | `7.951606e-05` | `4.384977e-01` | `False` | `True` | `True` | `True` | `True` |
| `isoresistance_redistribution` | `umbilical_bypass_shunt` | `4.384977e-01` | `4.034821e-01` | `5.526116e-01` | `False` | `True` | `True` | `True` | `True` |
| `isoresistance_redistribution` | `oxygenator_membrane_fouling` | `4.384977e-01` | `4.034821e-01` | `4.384977e-01` | `False` | `True` | `True` | `True` | `True` |
| `umbilical_bypass_shunt` | `oxygenator_membrane_fouling` | `0.000000e+00` | `0.000000e+00` | `5.526116e-01` | `True` | `False` | `False` | `True` | `True` |

---

## 4. Artifact Inventory, Exact Replay & Multi-Series Dimensional 3D Viewer

- **CLI command:** `wombmodels ovine-observability-model --config examples/ovine_observability_fixture.json --out <new-dir>`
- **Bundle kind:** `dimensional_ovine_observability` (registered in `KNOWN_BUNDLE_KINDS`, `DIMENSIONAL_BUNDLE_KINDS`, `DIMENSIONAL_SOURCE_KINDS`, and `RERUN_ENTRY_POINTS` as `ovine-observability/1`; disjoint from `DIMENSIONLESS_BUNDLE_KINDS` and `SOURCE_KINDS`).
- **Emitted outputs (`10` receipt-declared files + `receipt.json`):** `input_config.json`, `trajectory_nominal_support.csv`, `trajectory_isoresistance_redistribution.csv`, `trajectory_umbilical_bypass_shunt.csv`, `trajectory_oxygenator_membrane_fouling.csv` (each carrying T37's exact `56` mapped `DIMENSIONAL_AXIS_UNITS` columns), `pairwise_observability.csv`, `unpriced_dimensional_channels.csv` (`price: null`, `procurement_authorized: False`, `clinical_setpoints: False`), `ovine_observability_report.json`, `REPORT.md`, and `reproduction_plan.json`.
- **Multi-series dimensional 3D viewer:** `wombmodels visualize-twin --bundle <t38-bundle> --out <view-dir>` publishes `dimensional_twin_3d_visualization` with all `4` world traces and default unit-labeled axes `("time_s", "cerebral_do2_mL_per_s", "effective_umbilical_o2_mL_per_dL")`, while keeping all `17` legacy dimensionless visualization kinds and `T36`/`T37` dimensional visualizations byte-identical.
- **Exact replay & verification:** Verified in `tests/test_ovine_observability.py` (`23` focused tests) across fresh and relocated `rerun-bundle` (`ovine-observability/1` -> `reproduced_exact`), strict verification, fail-closed config/tamper guards, failed-counterexample `dimensional_software_checks_failed` qualification status, conservation (`<= 5.36e-14 mL`), and multi-series viewer rendering.

## 5. Explicit Limits

1. All parameters, units, and states are invented for software conditioning and structural identifiability proofs only — not calibrated ovine physiology or human-gestation predictions.
2. Every entry in `unpriced_dimensional_channels.csv` carries `price: null`, `procurement_authorized: False`, and `clinical_setpoints: False`; no hardware procurement or vendor specification is authorized.
3. Exact binary64 confounding holds for these matched synthetic parameterizations (`(15, 7.5) <-> (7.5, 15)` and dyadic `0.5` shunt/fouling with zero placental metabolism); real physiological shunts and oxygenators exhibit additional coupled nonlinearities.
4. Zero biological or clinical gates (`G1`–`G8`) advance.
