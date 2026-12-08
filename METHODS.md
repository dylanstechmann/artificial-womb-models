# Methods and output interpretation

## Evidence mapping

`config/evidence.json` is a bounded, manually reviewed ledger with review date 2026-10-06. It is not a systematic literature search. Each source keeps its class, species/model, actual developmental interval, stage coverage and excluded inference. Each claim cites known source IDs and preserves species and stages. Regulator discussions and institutional announcements cannot be upgraded into peer-reviewed experimental results by the validator.

Three claims are mandatory gaps: complete human gestation, surrogacy replacement and fewer congenital defects. A stage map shows records by species; it has no readiness percentage or weighted capability score. Requirements trace relevant evidence and unresolved questions. `partially_documented` describes some relevant evidence, not a satisfied engineering or clinical requirement. The ledger does not mathematically establish absence of evidence outside its selected sources.

## Abstract exchange fixture

All variables and coefficients are artificial and dimensionless. The stocks `S` (substrate) and `W` (waste) are abstract accounting quantities. `R` is a synthetic power reserve, distinct from those stocks. Powered exchange indicator `p` is one with wall power or positive reserve during an outage, and zero otherwise.

```text
dS/dt = p*u - k*S
dW/dt = k*S - p*c*W
dR/dt = -b  during backup use; otherwise 0
```

`u`, `k`, `c` and `b` are invented fixture rates. `R` is neither recharged nor replenished in this first release. The source of power determines abstract input and clearance; conversion continues when power is absent. These choices define a software test problem and are not a physiological description.

Constant-coefficient intervals use closed-form analytic transitions. Separate formulas handle zero conversion, zero clearance, and equal conversion/clearance rates; `expm1` reduces cancellation near equal rates. The solver partitions time at output samples, outage boundaries, monitor-fault boundaries and exact reserve-depletion events. Event intervals are half open: `[start, end)`. A row at a start boundary has the new event state; at an end boundary the event has ended. Numerical values use IEEE floating-point arithmetic. Nonfinite or substantially negative solutions produce a controlled error; tiny roundoff negatives may be clamped to zero.

With cumulative supplied amount `I`, converted amount `K`, cleared amount `C` and reserve usage `B`, the reported residuals are:

```text
substrate residual = S - S_initial - I + K
waste residual     = W - W_initial - K + C
total residual     = S + W + C - S_initial - W_initial - I
reserve residual   = R + B - R_initial
```

The interval fluxes follow the analytic stock transitions. Their identities provide internal numerical accounting checks. Small residuals establish accounting consistency in these equations; they do not validate model structure, parameter values or biology. Model discrepancy cannot be estimated without external measurements.

## Synthetic monitoring benchmark

The simulated sensor reads `S` plus seeded Gaussian fixture noise. Artificial bias intervals add a constant; dropout intervals produce a missing reading. With `requires_exchange_power` enabled, loss of both wall power and reserve also removes sensor readings, explicitly illustrating a shared power dependency.

The software alarm uses a missing reading or the absolute difference between the synthetic reading and **known simulated truth** exceeding an invented residual threshold. This is an oracle-residual test fixture. Real monitoring cannot usually access true substrate state, so this algorithm must not be presented as a deployable detector.

The monitor samples only at scheduled output timestamps, including the final endpoint. Extra integration rows at event boundaries have `sensor_sampled=false` and no reading or alarm; they do not consume random noise draws or count toward detector metrics. The output includes true/false positive and negative counts, recall, false-positive rate, and dimensionless delays from modeled fault onset to the first sampled alarm. Faults between samples can be missed. Consecutive loss-of-power segments form one fault episode. Undefined ratios and undetected faults are `null`. The first alarm within an interval can reflect overlapping faults; it does not identify a cause. These samples are not independent experiments, and noise realization and sampling cadence affect the metrics. The metrics establish software behavior under the supplied fixture, not reliability rates, clinical alarm performance or safe biological limits.

Exchange efficiency and consumption can be observationally confounded. A monitored concentration alone cannot identify every transport process or establish tissue delivery, growth, placentation, immune/endocrine function, organ maturity or a favorable long-term outcome. None of those mechanisms are modeled here.

## Dimensionless parameter observability

`identifiability-report` takes the original fixture configuration and the `trajectory.csv` produced by `simulate`. It requires the adjacent simulation receipt to bind those exact input and trajectory bytes, verifies every scheduled timestamp, and checks all event times and modeled power labels against the source configuration. Fits use scheduled substrate sensor readings and the modeled power schedule; they ignore hidden substrate truth, integrated fluxes and the generator's chosen rates.

For each pair of adjacent usable readings, the method approximates the integrated exchange balance:

```text
change in observed substrate ≈ powered_input × powered-time
                             − conversion × trapezoidal observed-substrate area
```

The integral-balance diagnostic uses ordinary least squares to estimate two invented rates. It reports normalized design rank, feature correlation and condition number. Because each interval's observed change and trapezoidal predictor both use its endpoint readings, its residual score is a balance-consistency diagnostic, not a forecast.

A complementary state model uses `dS/dt = u × powered_state(t) − k × S`, with a nonnegative initial state, powered input `u`, and conversion rate `k`. It propagates this one-stock model exactly over the fixture's piecewise-constant power schedule. A bounded one-dimensional profile search over `k` solves nonnegative least squares for initial state and input. The fit assumes independent Gaussian sensor error at the standard deviation declared in the fixture; scheduled readings during known bias intervals are excluded, and dropouts stay missing. The profile covariance is a local linear approximation. A 95% prediction interval combines that parameter covariance with the declared observation noise and can be unreliable near boundaries or when the design is weakly identified. If finite invertible local covariance is unavailable, point forecasts remain scored but interval coverage, width and uncertainty method are null, with an explicit availability flag and reason. A finite covariance does not prove structural identifiability.

The prospective forecast fits only unbiased scheduled observations with `time ≤ 0.7 × duration`; this cutoff is based on dimensionless time, not a fraction of usable intervals. It propagates the fitted state from the first training observation across the full modeled schedule and scores only later unbiased readings. Later readings never update the state or form predictors. Forecast RMSE, MAE, mean error, interval coverage and width are compared with a baseline that carries the last training observation forward. The temporal split is still one synthetic trajectory, not independent experimental validation. Sweep summaries report interval-available replicate counts separately from forecastable counts; coverage and width use only the available intervals.

The model assumes the fixture's power-source labels are known. Sensor noise, missed samples, synthetic fault injection, trapezoidal approximation and model mismatch can change the estimates and conditioning. A numerical estimate or full-rank design does not validate assumptions, demonstrate structural identifiability beyond these two parameters, or establish biological observability. There is no biological calibration, statistical confidence interval, hardware state inference or connection to a controller.

## Cadence, noise and event-timing design sweep

`design-sweep` runs nine bounded cadence/noise combinations: requested output-step factors of 0.5, 1 and 2 crossed with sensor-noise multipliers of 0, 1 and 2. If the source configuration contains monitor faults, each combination is run both with the configured bias/dropout intervals and with those injected monitor faults removed. If it contains any outage or monitor fault, each combination also uses a reflected event-timing profile, for up to 36 design conditions. Reflection maps every half-open interval `[start, end)` to `[duration-end, duration-start)`, preserving each interval's length and reflecting the schedule across the fixture midpoint. The comparison changes event location relative to the initial fixture state and output cadence; it is a deterministic timing sensitivity case, not a sampled outage distribution. Wall outages remain in both monitor-fault profiles, as do missing readings caused by the shared power dependency. Multipliers use the configuration's noise level as the reference; if that value is zero, the report records a small dimensionless reference derived from the fixture residual threshold. Each design condition uses 1–20 deterministic seeds, subject to a four-million scheduled-sample budget for the whole command. The fixture's maximum output resolution and noise bounds still apply, so a requested factor can be capped; both the requested factor and actual dimensionless setting are recorded.

Each synthetic trajectory is fit both with the integral-balance regression and with the nonnegative noise-aware state model. Generator-known rates are not passed into either fit; they are used only afterward to score parameter recovery. The prospective state forecast is trained through 70% of dimensionless duration and scored on later sensor values that were not used to fit parameters or as predictors. A last-training-reading baseline and approximate 95% prediction intervals are reported beside forecast error. The same-run and leave-one-seed-out balance residuals are retained for comparison but are labeled as consistency diagnostics because their interval predictors include observed endpoints. They are not predictive holdouts. Design summaries report forecastable replicate counts, median/nearest-rank 90th-percentile RMSE, baseline RMSE, nominal interval coverage and width. All designs share the same model family and event configuration; this is software robustness analysis, not independent experimental validation. Other summaries include the integral-fit estimable fraction, finite condition numbers, residual scale and synthetic parameter-recovery error. Replicate percentiles are descriptive and are not confidence intervals. A lower error, higher nominal coverage or better-conditioned design does not establish biological observability or recommend real measurement cadence.

## Transport solver accuracy

`verify-transport` refines the requested output step by factors of 1, 1/2, 1/4, 1/8 and 1/16, subject to the model's integration limits and a 100,000-total-timepoint budget. At every Euler output time it evaluates a separate closed-form reference for the constant-coefficient system

```text
x' = A x + f
A = [[−(exchange + transport + loss), transport],
     [transport, −(transport + loss)]]
f = [exchange × boundary, 0]
```

The reference decomposes the 2×2 matrix into its trace component and a traceless matrix whose square is a scalar multiple of the identity. It evaluates the resulting two-mode matrix exponential and the integrated constant forcing term, with limits for repeated or near-zero eigenvalues. It does not call the Euler update. `transport_convergence.csv` records requested and actual steps, maximum state error, RMSE and descriptive observed order; `finest_step_trajectory.csv` retains pointwise Euler/reference values and absolute errors. The report preserves the exact input and implementation hashes in its receipt. This verifies discretization accuracy for the stated equations and configuration only; it cannot determine whether those equations represent a biological system.

## Mechanics solver verification

`verify-mechanics` compares the production mechanics trajectory at every output time with a separately evaluated convolution of the piecewise-constant, signed dimensionless stress schedule and the Kelvin–Voigt exponential kernel. At zero elasticity it instead integrates each stress interval as linear creep. The command checks exact load boundaries, publishes per-timepoint and boundary errors, and rejects a result outside its scaled floating-point tolerance. The existing mechanics solver already applies exact constant-load transitions, so a refinement curve would imply an artificial discretization error; the convolution check is a consistency check, not a convergence or biological validation study.

## Transport parameter-regime matrix

`verify-transport-matrix` runs the same five-level Euler/reference comparison for the configured baseline and six deterministic rate profiles: zero dynamics, exchange only, transfer only, unequal coupled rates, high mixing and near-degenerate weak coupling. The near-degenerate case drives the two exchange/transfer modes close to a repeated eigenvalue while retaining a separate loss term. The derived rate coefficients are dimensionless software stress cases. Their steps are capped so `step × (boundary_exchange + intercompartment_transport + loss) ≤ 0.5`; the configured baseline keeps its requested step and must pass the solver's positivity check. The report includes each profile's exact configuration hash, rate values, requested/finest steps, convergence errors and pointwise finest-step errors. A global 160,000-timepoint budget bounds the bundle. These cases probe software behavior and do not estimate biological parameter ranges.

## Synthetic dimensional ovine partial-support fixture (T36)

`ovine-partial-support-model` is an additive, synthetic, source-bounded Ovis aries partial-fetal-support research twin. It is not calibrated physiology or a clinical controller. Time is seconds; blood inventory is mL; pressure is mmHg; blood flow is mL/s; gas content is mL gas/dL; and gas inventories and rates are mL gas and mL gas/s. Every value is invented for numerical conditioning.

For arterial and venous volumes `Va`, `Vv`, the compartment laws are `P=(V-V_unstressed)/C(V)` and `C(V)=C0*(1+g*(V/Vref-1))`, with positive volume and compliance required. With `D=Pa-Pv`, the signed flows are `Qs=D/Rs`, `Qu=(D+P_device)/Ru`, and `Qc=(-D+P_cardiac)/Rc`; unsupported reverse flow fails closed. Blood follows `dVa/dt=Qc-Qs-Qu` and `dVv/dt=Qs+Qu-Qc`.

Oxygen content is the sum of a Hill hemoglobin term and a dissolved term. A bounded bisection inversion recovers PO2 from content with explicit bracket, pressure-tolerance, content-tolerance and iteration failures. CO2 uses a linear content/PCO2 law. Every advective gas-inventory term is `0.01*Q*content`, converting mL/dL times mL/s to mL gas/s. Fetal and placental consumption/production and bounded oxygenator transfer enter explicit cumulative ledgers. The global residuals are `Δ(O2a+O2v)-O2_device+O2_fetal+O2_placental` and `Δ(CO2a+CO2v)-CO2_fetal-CO2_placental+CO2_removed`. The pH expression is an output-only surrogate and never enters a derivative.

Fixed-step RK4 advances the primary state and all cumulative terms on the same schedule, shortens only the terminal off-grid interval, and checks finite states and conservation after every substep. Independent tests cover a constant-compliance analytic trajectory, zero-source equilibrium, 1/2/4/8-substep fourth-order refinement, gas-source signs, inversion round trips, bounded transfer, malformed inputs and publication failure. These establish numerical behavior for the stated equations and fixture, not biological accuracy. CO2 buffering, ventilation, growth, maturation, shunts, multi-unit operation and clinical/device control are absent. The fixed umbilical-circuit volume is metadata, not hidden storage. See [the T36 qualification](OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md) for the artifact and exact-replay record.

## Synthetic dimensional ovine extensions and unit-labeled 3D viewer (T37)

`ovine-support-extensions-model` (Decision D26, [the T37 qualification](OVINE_SUPPORT_EXTENSIONS_QUALIFICATION_2026-12-07.md)) extends T36 additively without altering any T36 file: (1) event-split piecewise-constant umbilical-circuit resistance perturbation `R_u(t)` (knots pinned directly inside the RK4 substep schedule to preserve 4th-order convergence); (2) a strictly conserved synthetic saturable bicarbonate/dissolved CO2 partitioning law inverted by fail-closed monotonic bisection (`<= 1e-8 mL` residual); (3) a two-branch cerebral/visceral systemic split with a synthetic fetal shunt fraction `f_shunt`; and (4) an exact numerical reduction invariant verifying zero difference from T36 when extensions are disabled. All values remain invented conditioning fixtures with literal-`false` biological/clinical flags.

`visualize-twin` accepts T36 (`dimensional_ovine_partial_fetal_support`), T37 (`dimensional_ovine_support_extensions`), 4-world T38 (`dimensional_ovine_observability`), and 4-world T39 (`dimensional_ovine_handoff_compatibility`) through a segregated `DIMENSIONAL_SOURCE_KINDS` registry (`4` dimensional kinds), publishing `dimensional_twin_3d_visualization` (member of `DIMENSIONAL_BUNDLE_KINDS`, excluded from `DIMENSIONLESS_BUNDLE_KINDS`) with explicit physical unit labels on SVG/HTML axes, nullable-safe `pH_surrogate` handling (empty strings excluded from plottable axes, nonfinite literals rejected fail-closed), strictly T39-scoped monotonic `phase` column validation, and a prominent non-clinical banner, while leaving all 17 dimensionless visualization families (`dimensionless_twin_3d_visualization`) and T36/T37/T38 dimensional visualizations byte-identical.

## Held-out fault-detector benchmark (Wave 13A)

`benchmark-fault-detectors` (`dimensionless_fault_detector_benchmark`, rerun entry `benchmark-fault-detectors/1`, [qualification](FAULT_DETECTOR_BENCHMARK_QUALIFICATION_2026-12-08.md)) evaluates the frozen T29 `disagreement_freeze` and `balance_augmented_freeze` detectors on shuffled held-out fault onset schedules across `1×`, `2×`, and `4×` coupled noise multipliers using disjoint deterministic random streams and paired no-fault controls, without modifying pinned `common_cause_fault.py`. Optional `--calibrate-thresholds` fits a shared multiplier from `12` separate calibration controls; optional `--compare-actuator-thresholds` holds sensor thresholds at the shared fit and fits `actuator_threshold` separately on matched paired seeds. Each bundle emits `benchmark_plan.json` alongside `source_config.json` (plus conditional `calibration_runs.csv`) for scrubbed-subprocess exact-byte replay. All rates, thresholds, and delays are dimensionless software quantities; passing runs establish deterministic code behavior only, never alarm reliability or clinical safety.

## Synthetic dimensional ovine multi-world observability counterexample (T38)

`ovine-observability-model` (Decision D27, `dimensional_ovine_observability`, rerun entry `ovine-observability/1`, [the T38 qualification](OVINE_OBSERVABILITY_QUALIFICATION_2026-12-08.md)) imports T36 and T37 strictly read-only (`0` edits to all T36/T37 files) and integrates four matched synthetic `Ovis aries` worlds (`nominal_support`, `isoresistance_redistribution`, `umbilical_bypass_shunt`, `oxygenator_membrane_fouling`) with zero placental metabolism (`placental_o2_consumption_mL_per_s = 0.0`). Two exact IEEE 754 binary64 witnesses — parallel branch-resistance swap `(15.0, 7.5) <-> (7.5, 15.0)` and dyadic `0.5` umbilical bypass shunt vs `0.5×` oxygenator transfer scaling — produce exact `0.0` maximum absolute difference across all `30` bulk/circuit-boundary channels (`4/6` world pairs separated). Regional `DO2` alone and pre-remixing exchange alone each separate `5/6` pairs; combining both separates all `6/6` pairs. Each trajectory emits T37's `56` mapped `DIMENSIONAL_AXIS_UNITS` columns (rendered as a 4-trace `dimensional_twin_3d_visualization` with default axes `time_s`, `cerebral_do2_mL_per_s`, `effective_umbilical_o2_mL_per_dL`), accompanied by `pairwise_observability.csv` and `unpriced_dimensional_channels.csv` (`price: null`, `procurement_authorized: false`, `clinical_setpoints: false`). Every value is invented; zero biological or clinical gates advance.

## Synthetic dimensional ovine support-change handoff counterexample (T39)

`ovine-handoff-compatibility-model` (Decision D28, `dimensional_ovine_handoff_compatibility`, rerun entry `ovine-handoff-compatibility/1`, [the T39 qualification](OVINE_HANDOFF_COMPATIBILITY_QUALIFICATION_2026-12-08.md)) imports T36 and T37 strictly read-only (`0` edits to all T36/T37/T38 files) and integrates four synthetic `Ovis aries` worlds (`staged_change`, `abrupt_change`, `late_change`, `overshoot_settle`) across change window `[15.0, 35.0) s` to identical final `R_u = 22.0 mmHg*s/mL`. Phase 1 accumulates `cumulative_cerebral_do2_mL` via fourth-order (`O(h^4)`) RK4 substep quadrature (`substep * (d1 + 2*d2 + 2*d3 + d4) / 6`), while Phase 2 RK4-integrates `[38.0, 60.0] s` continuously from the deep-copied `staged_change` settle state (recording rebased within-phase drift `<= 1.99e-13 mL` and disclosing explicit `phase_seam_projection_delta` across all 6 primary ODE states for counterfactual worlds). Post-settle bulk differences are exact binary64 `0.0` across all `6` pairs while handoff metrics separate all three non-staged worlds from `staged_change`; `unpriced_handoff_channels.csv` keeps `price: null`, `procurement_authorized: false`, and `clinical_setpoints: false`.

## Dimensionless alarm confirmation and AR(1) persistence benchmark (Wave 14B)

`benchmark-alarm-persistence` (`dimensionless_alarm_persistence_benchmark`, rerun entry `benchmark-alarm-persistence/1`, [qualification](ALARM_PERSISTENCE_QUALIFICATION_2026-12-08.md)) fits the `4×`-noise `separate_actuator` threshold multipliers directly in-memory via `fault_benchmark._fit_policies` (`0` edits to `common_cause_fault.py` or `fault_benchmark.py`, zero `.zip` inputs) and compares `2`-sample combined (`current`), `2`-sample separate actuator (`separate_two`), and `3`-sample separate actuator (`separate_three`) confirmation across dimensionless offset durations `{0.5, 1.0, 3.0}` and stationary Gaussian AR(1) lag-one correlations `rho in {0.0, 0.5, 0.9}` on disjoint noise streams, reporting both endpoint-inclusive and strictly before-end detections alongside paired control false alarms (`persistence_plan.json` exact-byte rerun parity). Every quantity is strictly dimensionless; zero physical units or clinical alarm limits are implied.

## Reproducibility and publication

Commands preserve the exact original input bytes. `receipt.json` records their SHA-256, package/Python versions, implementation file hashes, and each output's SHA-256 and byte count. The source URLs in the evidence ledger are bibliographic links, not archived or hash-pinned copies of the external pages. Re-review is necessary when expanding or updating a claim.

No clock timestamp enters offline artifacts, so repeated identical runs using the same implementation and Python environment produce identical bytes. The output directory is created exclusively; existing destinations, including empty directories, are rejected. Artifact files are published atomically using same-filesystem hard links from a staging directory; the receipt is published last. The **entire directory is not atomically renamed**. A failed publication can leave an incomplete destination without a receipt. Consumers must require and verify all receipt hashes before accepting a bundle; choose a fresh destination for a retry. File systems without hard-link support raise an error rather than weakening publication guarantees.

Input JSON is capped at 16 MB, 64 nested container levels and 256 digits per integer. Duplicate keys and nonfinite numeric literals are rejected, simulations cap output/event counts, and configurations cannot select executable code or device endpoints. The optional loopback ResearchDesk request has a 30-second timeout and a separate 2 MB response cap, disables environment proxies and rejects redirects.
