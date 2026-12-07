# Ovine partial-support extensions qualification — T37 / D26 (2026-12-07)

## Scope and scientific boundary

This is an AI-assisted, offline, additive **synthetic dimensional `Ovis aries` partial-fetal-support extensions research twin** (Task **T37**, Decision **D26**). It builds additively on **T36** ([OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md](OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md)) while keeping all four dedicated T36 files (`OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md`, `src/wombmodels/ovine_partial_support.py`, `examples/ovine_partial_support_fixture.json`, and `tests/test_ovine_partial_support.py`) 100% byte-identical. Under Decision **D26**, shared `tests/test_reproduction.py` is unpinned from T36's evidence list so new standalone rerun registrations do not create false pin drift, while T36's four dedicated pins remain intact.

Every parameter, unit value, and initial condition is invented for numerical conditioning only. This fixture is **not** calibrated ovine physiology, a clinical controller, a human-gestation predictor, a source of clinical setpoints, or a hardware endpoint. It advances zero biological or clinical gates (`G1`–`G8` remain unchanged).

Runtime uses the Python standard library only (`dependencies = []`). Inputs are bounded JSON and cannot select code or hardware.
- Numerical core: [src/wombmodels/ovine_support_extensions.py](src/wombmodels/ovine_support_extensions.py)
- Canonical fixture: [examples/ovine_support_extensions_fixture.json](examples/ovine_support_extensions_fixture.json)
- CLI: `wombmodels ovine-support-extensions-model --config CONFIG --out NEW_DIR`
- Bundle kind: `dimensional_ovine_support_extensions` (registered in `KNOWN_BUNDLE_KINDS` and `DIMENSIONAL_BUNDLE_KINDS`, disjoint from `DIMENSIONLESS_BUNDLE_KINDS`)
- Exact-rerun entry: `ovine-support-extensions/1`
- Offline unit-labeled 3D viewer: `wombmodels visualize-twin --bundle BUNDLE --out NEW_DIR` publishes `dimensional_twin_3d_visualization` (for both T36 and T37, preserving all 17 legacy dimensionless visualization kinds byte-identical).

## Equations and extensions

All ten T36 dimensional units (`s`, `mL`, `mmHg`, `mmHg_s_per_mL`, `mL_per_mmHg`, `mL_per_s`, `mL_gas_per_dL`, `mL_gas`, `mL_gas_per_s`, `g_per_dL`) are preserved verbatim alongside `fraction: dimensionless_fraction`.

1. **Event-split circuit-resistance perturbation `R_u(t)` with knot pinning:**
   ```text
   R_u(t) = R_u0 + delta_R_u   for t in [start_s, end_s)
          = R_u0               otherwise
   ```
   When `delta_R_u > 0`, interior event knots (`start_s`, `end_s`) are pinned into the integration mesh so no RK4 substep straddles a resistance jump; every substep integrates a constant smooth regime `R_u(t_k^+)`, preserving fourth-order convergence across discontinuous steps.
2. **Conserved synthetic bicarbonate/buffer CO2 partitioning with fail-closed inversion:**
   ```text
   C_CO2(PCO2) = k_CO2 * PCO2 + B_max * PCO2 / (K_B + PCO2)
   ```
   Strictly monotonic for all `PCO2 >= 0` (`dC_CO2/dPCO2 >= k_CO2 > 0`). Total arterial and venous CO2 inventories remain conserved ODE states (`0.01 * Q * C` advection); `PCO2` is inverted via bounded fail-closed bisection (rejecting bracket exhaustion, content-tolerance failure, and iteration exhaustion without clipping). At `B_max = 0`, the law reduces identically to T36's linear `k_CO2 * PCO2`.
3. **Two-branch parallel cerebral/visceral systemic split and synthetic fetal shunt fraction (`f_shunt`):**
   ```text
   1 / R_s   = 1 / R_cer + 1 / R_vis
   Q_cer     = (Pa - Pv) / R_cer,    Q_vis = (Pa - Pv) / R_vis,    Q_s = Q_cer + Q_vis
   Q_shunt   = f_shunt * Q_u,        Q_u_eff = (1 - f_shunt) * Q_u
   O2_dev    = (1 - f_shunt) * min(max_O2,  k_O2  * max(0, PO2_dev - PO2_a))
   CO2_dev   = (1 - f_shunt) * min(max_CO2, k_CO2 * max(0, PCO2_a - PCO2_dev))
   ```
   Cerebral and visceral flows sum identically to `Q_s`, effective-exchange and shunted umbilical flows sum identically to `Q_u`, branch return gas contents fail closed if negative, and isoresistance redistribution (`1/R_cer + 1/R_vis = const`) preserves total `Q_s`, `Pa`, and `Pv` while shifting regional `Q_cer`/`Q_vis` and cerebral/visceral `DO2`.

## Verified numerical outcomes

Measured on Python 3.12 with [tests/test_ovine_support_extensions.py](tests/test_ovine_support_extensions.py) and [tests/test_visualizations_dimensional.py](tests/test_visualizations_dimensional.py):

- **Exact reduction invariant to T36:** Setting `delta_R_u = 0`, `B_max = 0`, `R_cer = R_vis = 2 * R_s_T36 = 10.0 mmHg·s/mL`, `cerebral_o2_consumption_fraction = cerebral_co2_production_fraction = 0.5`, and `f_shunt = 0` reproduces all shared T36 trajectory and cumulative-ledger outputs with maximum absolute difference **`0.0`** across every row and shared column.
- **Canonical conservation residuals (`examples/ovine_support_extensions_fixture.json`, 7 output samples, pinned knots `[0.12, 0.28] s`, 12 accepted substeps):**
  - `arterial_blood`: `1.5432100042289676e-14 mL`
  - `venous_blood`: `1.970645868709653e-14 mL`
  - `total_blood`: `2.842170943040401e-14 mL`
  - `systemic_branch_blood`: `5.551115123125783e-17 mL`
  - `umbilical_shunt_blood`: `5.551115123125783e-17 mL`
  - `global_o2`: `2.8366794590367617e-15 mL`
  - `global_co2`: `1.0974128371440614e-14 mL`
  All seven residuals are more than five orders of magnitude below the `1e-8 mL` conservation ceiling.
- **Piecewise constant-compliance analytic verification & 4th-order RK4 convergence across off-grid resistance knots (`[0.11, 0.24] s`, `delta_R_u = 6.0 mmHg·s/mL`, `duration = 0.35 s`):**
  - Terminal arterial-volume errors at `1, 2, 4, 8` substeps per knot-free interval: `7.789267897351237e-09 mL`, `4.770583927893313e-10 mL`, `2.9530156098189764e-11 mL`, `1.8332002582610585e-12 mL`.
  - Successive refinement ratios: **`16.328`**, **`16.155`**, **`16.109`** (confirming fourth-order convergence across pinned discontinuous clamping steps; final error `< 2e-12 mL`).
- **Fresh and relocated exact replay & unit-labeled 3D viewer:**
  - `rerun-bundle` returns `reproduced_exact` on both fresh and relocated renamed bundles (original deleted) with byte-identical `reproduction_report.json` and `receipt.json`, and rejects one-byte mutations before child execution.
  - `visualize-twin` publishes `dimensional_twin_3d_visualization` for both T36 and T37 with explicit unit labels on SVG/HTML axes, single-CSV and multi-CSV support, safe nullable `pH_surrogate` handling (validated finite when present, excluded from plottable axes when empty, fail-closed on nonfinite), and zero byte drift across all 17 legacy dimensionless visualization kinds (`len(SOURCE_KINDS) == 17`, `len(ALL_KNOWN_AXES) == 95`).

## Limitations and non-advancement

- Every numeric parameter and initial state is invented for numerical conditioning only; none is fitted to ovine experiments or intended for physiological or clinical use.
- The synthetic CO2 buffer curve is a two-parameter algebraic saturation model, not Henderson–Hasselbalch electrolyte, Bohr/Haldane, renal, or full acid-base physiology.
- The two-branch systemic split and umbilical bypass fraction are lumped synthetic partitions, not calibrated fetal cerebral autoregulation or anatomical ductus venosus / foramen ovale hemodynamics.
- `pH_surrogate` remains strictly output-only with no dynamic feedback.
- T37 is registered under `G3`/`U05` depending on `T36`. `G3` and all biological/clinical gates (`G1`–`G8`) remain unadvanced.
