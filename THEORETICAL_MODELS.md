# Theoretical modules and future measured-data contract

The legacy modules below turn two research questions into inspectable dimensionless equations. Their settings are dimensionless code fixtures. A developmental stage label organizes a question; it does not assign a biological mechanism, parameter, or time scale to that stage. T36, additive T37, additive T38, and additive T39 are separate, explicitly reviewed synthetic dimensional contracts and are not evidence that the legacy fixtures have units.

## Transport across two abstract compartments

The transport fixture represents a boundary, an interface stock `c₁`, and a core stock `c₂`:

```text
dc₁/dt = e(cᵦ − c₁) − d(c₁ − c₂) − ℓc₁	dc₂/dt = d(c₁ − c₂) − ℓc₂
```

`e` is boundary exchange, `d` is intercompartment transfer, and `ℓ` is a first-order loss. All quantities are dimensionless. Equal abstract capacities make internal transfer cancel in the discrete inventory. The software reports both state values, the interface-to-core gradient, boundary flux, loss, and the accounting residual. The alternative has their combined capacity and the same single boundary pathway: for `C = (c₁ + c₂)/2`, its equation is `dC/dt = (e/2)(cᵦ − C) − ℓC`. The factor of one half matches exchange per total capacity, so rapid internal mixing approaches this reference. The comparison is a difference in fixture trajectories, not data-driven model selection.

This equation can later be compared with paired boundary and internal measurements. A known boundary and the full core trace alone are still insufficient for globally unique exchange/transfer estimates: at zero initial states, `(e,d,ℓ)` and `(2d,e/2,ℓ)` give the same core equation and trajectory. Spatial measurements at equilibrium also leave a common rate-scale ambiguity. The new `transport-identifiability` command constructs these counterexamples, including distinct transient interface traces, from an [invented fixture](examples/transport_identifiability_fixture.json). Paired transient states can distinguish the illustrated pair; this is not a general identifiability guarantee for noisy or differently structured models. The derivation and future measured-data question are in [interface feasibility](INTERFACE_FEASIBILITY.md).

A biological data contract also needs the actual species, one developmental stage interval, model-system type, independent-unit IDs or an explicit missing-ID label, comparator, assay units, calibration, measurement uncertainty, raw-data license, and hashes. `schemas/developmental-observation.schema.json` records those fields without treating synthetic rows as assays.

## Viscoelastic response

The mechanics fixture uses a Kelvin–Voigt element under piecewise-constant dimensionless stress:

```text
η dε/dt + Eε = σ(t)
```

The exact solution is used between load changes. The report exposes strain over time and the dimensionless strain-response time `η/E` when `E > 0` (the current output calls this `relaxation_time`). An instantaneous linear-elastic response `ε = σ/E` supplies an alternative trajectory. It omits time-dependent strain response and is only a theory contrast. Estimating both parameters from future data requires a calibrated stress history, measured strain over time, independent replicate identities, and enough changing input to separate elasticity from viscosity.

Here `η/E` characterizes response under imposed stress, including creep and
recovery. Under held strain after a step, `dε/dt = 0` and `σ = Eε`; an ideal
Kelvin–Voigt element does not show finite exponential stress relaxation.
Do not equate its time constant with a published stress-relaxation half-time.
The [feasibility strategy](FEASIBILITY_STRATEGY.md) identifies an early mouse
niche source motivating a distinct future loading/observation contract;
this fixture remains uncalibrated.

## Keeping developmental tracks separate

Each fixture names one track: preimplantation, implantation/placentation, postimplantation embryonic development, partial fetal support, transition to neonatal life, or developmental outcomes. The code does not concatenate them. Each future measured record must cite the source used for its staging and keep species and the source's developmental interval intact. A culture-day label cannot be converted to an in-vivo embryonic day without a reviewed mapping.

## Dimensional ovine partial-support contract (T36)

T36 adds an offline Ovis aries partial-fetal-support state with seconds, mL blood, mmHg, mL/s blood flow, mL gas/dL content, and mL gas/s source/sink rates. It combines volume-dependent compliance and pressure-driven flows with oxygen content inversion, linear CO2 content, donor-path advection and cumulative blood/gas ledgers. Its equations, analytic constant-compliance reference, RK4 refinement study, residual checks and replay contract are recorded in [METHODS.md](METHODS.md) and [OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md](OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md).

All dimensional values are invented for numerical conditioning. Units and the species/scope label do not make this a measured ovine model, a physiological calibration, a human prediction, a clinical recommendation or a device setpoint. The fixed circuit volume is not a conserved state, the pH surrogate has no feedback, and no developmental or clinical gate advances.

Additive **T37** ([OVINE_SUPPORT_EXTENSIONS_QUALIFICATION_2026-12-07.md](OVINE_SUPPORT_EXTENSIONS_QUALIFICATION_2026-12-07.md), Decision D26) leaves T36 byte-identical while adding event-split circuit-resistance perturbation `R_u(t)`, conserved synthetic bicarbonate/buffer CO2 partitioning, a two-branch cerebral/visceral systemic split plus synthetic fetal shunt fraction, and unit-labeled dimensional `visualize-twin` (`dimensional_twin_3d_visualization`), reducing numerically to T36 when extensions are disabled and still advancing zero biological or clinical gates.

Additive **T38** ([OVINE_OBSERVABILITY_QUALIFICATION_2026-12-08.md](OVINE_OBSERVABILITY_QUALIFICATION_2026-12-08.md), Decision D27) leaves both T36 and T37 byte-identical while constructing a four-world synthetic dimensional observability counterexample (`ovine-observability-model`, `dimensional_ovine_observability`, `ovine-observability/1`) using exact IEEE 754 binary64 witnesses (`(15.0, 7.5) <-> (7.5, 15.0)` isoresistance swap and dyadic `0.5` umbilical bypass shunt vs `0.5×` oxygenator fouling). Bulk and circuit-boundary channels separate only `4/6` pairs (`5/6` with regional `DO2` or pre-remixing exchange alone; `6/6` only when both unpriced dimensional channel families are observed together). All channel prices remain `null`, multi-series 4-trace dimensional `visualize-twin` preserves all 17 dimensionless kinds and T36/T37 byte-identically, and zero biological or clinical gates advance.

Additive **T39** ([OVINE_HANDOFF_COMPATIBILITY_QUALIFICATION_2026-12-08.md](OVINE_HANDOFF_COMPATIBILITY_QUALIFICATION_2026-12-08.md), Decision D28) leaves all T36, T37, and T38 files byte-identical while constructing a four-world synthetic dimensional support-change handoff counterexample (`ovine-handoff-compatibility-model`, `dimensional_ovine_handoff_compatibility`, `ovine-handoff-compatibility/1`). Four worlds (`staged_change`, `abrupt_change`, `late_change`, `overshoot_settle`) reach the same final umbilical resistance (`22.0 mmHg*s/mL`) and share an exact IEEE 754 binary64 `0.0` post-settle bulk trajectory (continuously RK4-integrated over `[38.0, 60.0] s` from the common `staged_change` settle seed with explicit `phase_seam_projection_delta` disclosure and rebased conservation drift `<= 1.99e-13 mL`), while Phase-1 handoff metrics using `O(h^4)` RK4 substep cerebral `DO2` quadrature separate every non-staged world from `staged_change`. All channel prices remain `null`, 4-trace dimensional `visualize-twin` strictly scopes and validates the `phase` column on T39 while keeping all 17 dimensionless kinds and T36/T37/T38 visualizations byte-identical, and zero biological or clinical gates advance.

## Evidence and validation gate

The present modules support model comparison and generate candidate observables. They contain no embryo, animal, patient, device, or organoid measurements. Before a fitted model can make a biological statement, a pinned and licensed dataset must include independent biological units, the prespecified comparator, raw observations or a documented author-summary-only status, calibration and uncertainty, missingness and adverse outcomes, and a frozen group-level split. The model and analysis plan must be frozen before the held-out units are opened. The two synthetic fixtures are method-development scaffolds, not a surrogate for that benchmark.
