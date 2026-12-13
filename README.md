# Artificial womb models

This is a personal hobby and learning project, developed with substantial assistance from AI coding tools.

An open research software project investigating **complete human ectogenesis: development from IVF through birth outside a human uterus**. A wall-powered artificial womb that could eventually remove the need for gestational surrogacy is the long-term ambition. The first release makes the evidence gaps inspectable and the software experiments reproducible.

The repository contains a curated stage/evidence map, abstract dimensionless exchange/monitoring fixtures, synthetic dimensional ovine fixtures (`T36–T39`), and Decision `D29` retrospective empirical biophysics & systems-engineering benchmarks (`placental-transport-benchmark`, `niche-relaxation-benchmark`, `avascular-diffusion-benchmark`, `carbon-partitioning-benchmark`, `ap-oxygenator-benchmark`, `causal-state-estimation-benchmark`). Its outputs measure software behavior. Complete human gestation, replacement of surrogacy and fewer congenital defects remain unassessed or undemonstrated in both [EVIDENCE.md](EVIDENCE.md) and `config/evidence.json` (`54` owner-reviewed sources synced on `2026-12-10` with explicit `review_tier: owner_reviewed_external_pending`, preserving `5/5` human transitions as `not_reported` and emitting the offline zero-network Species × Stage Coverage & Failure-Wall Atlas via `evidence-report`). The project evidence map is not an independent scientific review; [OWNER_REVIEW_LOG_2026-12-08.md](OWNER_REVIEW_LOG_2026-12-08.md) records the bounded `2026-12-08` owner-review curation pass, [AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md](AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md) summarizes advisory pre-audit triage for `R-17`–`R-24` ahead of `2027-01-09`, independent external specialist review (`T05`/`T06`) remains pending, and zero biological or clinical gates advance.

The [master program plan](PROGRAM_PLAN.md) defines the owner goal: owned equipment for at least one successful surrogate-free gestation, assuming 100+ embryos available upstream; one or a few concurrent gestations counts as success and larger concurrency with a common birth date is an aspiration, not a requirement. It adds computer/laboratory feedback and physical engineering; AI/robot care and development goals are tracked in a separate private repository. The [current progress comparison](PROGRAM_STATUS.md) and [versioned register](config/program/roadmap.json) distinguish completion requirements from demonstrated software/source contributions and unestablished biological capabilities.

The [research program](RESEARCH_PROGRAM.md) supplies the detailed transition and benchmark contracts. The [implementation roadmap](ROADMAP.md) retains the numerical, uncertainty and portable-verification history. Use the master plan and register to select new work.

The [machine concept design](SYSTEM_DESIGN.md) proposes an individual continuous gestation unit, a dedicated support/observation station and a neonatal transition station. It specifies functional requirements, alternative interfaces, outcome assessment and research gates. Complete human embryo-to-birth support remains unestablished; the document is an AI-assisted research architecture, not a build specification or a guarantee of a healthy child.

Start with the [document map](DOCUMENT_MAP.md), which groups every root document, or jump to the [quick start](#quick-start), the [in silico modeling work](#in-silico-design-and-modeling) or the [command reference](#command-reference).

The [frontier versus established boundary](docs/FRONTIER_VS_ESTABLISHED.md) separates reproduced software behavior from open biological evidence mapping and the long-term complete-human-ectogenesis ambition.

## Quick start

Python 3.10 or newer; the runtime has no third-party dependencies.

```bash
python -m venv .venv
. .venv/bin/activate        # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e .
wombmodels simulate --config examples/exchange_fixture.json --out artifacts/exchange-v1
wombmodels identifiability-report --config examples/exchange_fixture.json --trajectory artifacts/exchange-v1/trajectory.csv --out artifacts/identifiability-v1
wombmodels verify-bundle --bundle artifacts/exchange-v1 --strict
wombmodels rerun-bundle --bundle artifacts/exchange-v1 --out artifacts/exchange-reproduction-v1
wombmodels rerun-bundle --bundle artifacts/identifiability-v1 --out artifacts/identifiability-reproduction-v1
wombmodels verify-bundle --bundle artifacts/exchange-reproduction-v1 --strict
python -W error::ResourceWarning -m unittest discover -s tests
```

Every output directory must be new, so repeat a command with a different `--out`. Legacy numerical outputs (`T17–T35`) are dimensionless software fixtures. T36 (D25), additive T37 (D26), additive T38 (D27), and additive T39 (D28) are explicitly reviewed synthetic ovine partial-support and handoff fixtures declaring units and species for numerical conditioning and structural observability analysis. Decision **D29** (`2026-12-10`) additionally authorizes living subpackages (`src/wombmodels/physics/`, `src/wombmodels/benchmarks/`, `src/wombmodels/engineering/`, pure Python stdlib, recursively hashed into every `receipt.json`) for retrospective dimensional biophysical and systems-engineering benchmarking with explicit nuisance-parameter uncertainty propagation (`placental-transport-benchmark`, `niche-relaxation-benchmark`, `avascular-diffusion-benchmark`, `carbon-partitioning-benchmark`, `ap-oxygenator-benchmark`, `causal-state-estimation-benchmark`); none implies prospective biological validation, clinical relevance, human prediction, physiological setpoints, or experimental protocols. In a fresh clone, the tests that audit locally held source files are reported as skipped rather than passed; see [Development and verification](#development-and-verification).

## What you can run

The [program status workflow](config/program/README.md) checks pinned local evidence and transitive task dependencies, then publishes a fresh receipt-backed status bundle. It cannot establish scientific acceptance or advance a biological gate.

The [machine concept schematic](config/schematics/ectogenesis_platform_v1.json) renders the automation-first platform layout (containment, fluidics, monitoring/control and robotic servicing with human override) as a standalone SVG/HTML page via `python -m wombmodels.schematics --config config/schematics/ectogenesis_platform_v1.json --out <new-dir>`. It is a concept layout for planning and criticism, not a build specification.

`visualize-twin` turns any verified trajectory bundle across all **17** dimensionless repository trajectory bundle kinds — the **3** foundational dimensionless models (`simulate` `synthetic_exchange_software_fixture`, `transport-model` `dimensionless_transport_theory`, `mechanics-model` `dimensionless_mechanics_theory`) plus all **14** D12 trajectory twin families (`T19–T23`, `T27–T35`: growth-scaling, spatial-delivery, growth-mechanics, whole-path, mechanical, reciprocal, sensor-failover, common-cause-fault, multi-unit-contention, transition-demand, station-observability, cue-divergence, mechanical-cue, and shunt-redistribution; 100% of dimensionless repository trajectory models, published byte-identically as `dimensionless_twin_3d_visualization`) — as well as the **4** explicitly reviewed synthetic dimensional ovine kinds (`ovine-partial-support-model` T36, `ovine-support-extensions-model` T37, 4-world `ovine-observability-model` T38, and 4-world `ovine-handoff-compatibility-model` T39 on `examples/ovine_handoff_compatibility_fixture.json`, published separately as unit-labeled `dimensional_twin_3d_visualization` with non-clinical notices) into a self-contained 3D trajectory viewer. Open its `index.html` in a browser to select three observables, toggle variants or `(mode/world, variant)` traces, rotate and zoom. Under **Inspect samples**, choose a visible trace and enter a sample number to read its values and mark the corresponding point, including points between the hover targets. Use `trajectory.svg` for a static preview without JavaScript. The viewer works offline with no external libraries or network requests. Dimensionless axes carry no physical units; dimensional T36/T37/T38/T39 axes show explicit invented conditioning units and never imply biological calibration or clinical relevance.

### In silico design and modeling

Decision D12 (2026-10-17) made modeling the physical system in silico the program's working mode rather than a phase to finish; the [correction record](INSILICO_MODELING_CORRECTION_2026-10-17.md) explains why. The T17–T35 designs are in silico concepts and their fixtures are artificial dimensionless software constructs. T36 (D25), additive T37 (D26), additive T38 (D27), and additive T39 (D28) are explicitly reviewed synthetic dimensional Ovis aries partial-fetal-support and handoff-compatibility exceptions with declared units, conservation, causal gas/hemodynamics, exact binary64 observability counterexamples, handoff-compatibility witnesses and numerical qualification. None carries physiological calibration, biological prediction, clinical relevance, a setpoint or machine-control output, and no synthetic result is registered as a biological assay.

| Task | Deliverable | Where |
| --- | --- | --- |
| T17 | Whole-system design of the early exchange interval: one shared function skeleton with living-interface, staged-support and synthetic-replacement variants | [design](WHOLE_SYSTEM_INSILICO_DESIGN_2026-10-17.md), [schematic v2](config/schematics/early_exchange_system_v2.json) |
| T18 | The same system carried through sustained exchange, fetal maturation and neonatal transition | [design](WHOLE_INTERVAL_INSILICO_DESIGN_2026-10-17.md), [schematic v3](config/schematics/whole_interval_system_v3.json) |
| T19 | Growth-paced capacity-scaling exchange fixture | `growth-scaling-model` |
| T20 | Spatial internal-delivery identifiability fixture | `spatial-delivery-model` |
| T21 | Integrated whole-path system twin across the interface variants | `whole-path-twin` |
| T22 | Growth-accommodation wall mechanics | `growth-mechanics-model` |
| T23 | Coupled mechanical twin (one-way wall coupling) | `mechanical-twin-model` |
| T24 | Minimum-measurement acquisition specification computed from the twin | `acquisition-spec-model` |
| T25 | Platform and resource decision worksheet from that specification; prices stay unknown | `platform-requirements-model` |
| T26 | Numerical stability, exact event accounting and convergence qualification of the fixture solvers | [qualification](NUMERICAL_INTEGRATION_QUALIFICATION_2026-10-22.md) |
| T27 | Damage-gated reciprocal wall-to-fluidic bulk-leak experiment | `reciprocal-twin-model` |
| T28 | Independent-sensor disagreement and frozen-supplement fallback | `sensor-failover-model` |
| T29 | Common-cause sensor reference & actuator fault | [COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md](COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md), `common-cause-fault-model` |
| T30 | Multi-unit shared-reservoir contention and boundary-blindness experiment | [MULTI_UNIT_CONTENTION_QUALIFICATION_2026-11-12.md](MULTI_UNIT_CONTENTION_QUALIFICATION_2026-11-12.md), `multi-unit-contention-model` |
| T31 | Concurrent transition demand and shared-station contention experiment | [TRANSITION_DEMAND_QUALIFICATION_2026-11-13.md](TRANSITION_DEMAND_QUALIFICATION_2026-11-13.md), `transition-demand-model` |
| T32 | Delay-matched shared-station observability counterexample and operational station-channel addendum | [STATION_OBSERVABILITY_QUALIFICATION_2026-11-15.md](STATION_OBSERVABILITY_QUALIFICATION_2026-11-15.md), `station-observability-model` |
| T33 | Stage-gated developmental-cue and tissue-use divergence counterexample and operational cue/maturation addendum | [CUE_DIVERGENCE_QUALIFICATION_2026-12-06.md](CUE_DIVERGENCE_QUALIFICATION_2026-12-06.md), `cue-divergence-model` |
| T34 | Anisotropic mechanical boundary-cueing and axis-polarity counterexample and operational biaxial-strain/polarity addendum | [MECHANICAL_CUE_QUALIFICATION_2026-12-06.md](MECHANICAL_CUE_QUALIFICATION_2026-12-06.md), `mechanical-cue-model` |
| T35 | Vascular shunt-redistribution and edema-masking counterexample and operational branch-maturation/edema addendum | [SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md](SHUNT_REDISTRIBUTION_QUALIFICATION_2026-12-06.md), `shunt-redistribution-model` |
| T36 | Synthetic dimensional ovine partial-fetal-support oxygen/CO2/pressure-flow research twin; units are not calibration or setpoints | [OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md](OVINE_PARTIAL_SUPPORT_QUALIFICATION_2026-12-07.md), `ovine-partial-support-model` |
| T37 | Additive synthetic dimensional ovine extensions (event-split R_u(t) clamping, synthetic CO2 buffer, cerebral/visceral split, fetal shunt, unit-labeled 3D viewer); units are not calibration or setpoints | [OVINE_SUPPORT_EXTENSIONS_QUALIFICATION_2026-12-07.md](OVINE_SUPPORT_EXTENSIONS_QUALIFICATION_2026-12-07.md), `ovine-support-extensions-model` |
| T38 | Additive synthetic dimensional ovine 4-world observability counterexample (isoresistance swap + dyadic shunt-vs-fouling exact binary64 witnesses, unpriced dimensional channel ledger, 4-trace dimensional 3D viewer); units are not calibration or setpoints | [OVINE_OBSERVABILITY_QUALIFICATION_2026-12-08.md](OVINE_OBSERVABILITY_QUALIFICATION_2026-12-08.md), `ovine-observability-model` |
| T39 | Additive synthetic dimensional ovine support-change handoff compatibility counterexample (staged vs abrupt vs late vs overshoot, settled post-handoff identity, unpriced handoff channel ledger, 4-trace dimensional 3D viewer); units are not calibration or setpoints | [OVINE_HANDOFF_COMPATIBILITY_QUALIFICATION_2026-12-08.md](OVINE_HANDOFF_COMPATIBILITY_QUALIFICATION_2026-12-08.md), `ovine-handoff-compatibility-model` |

T32 proves that identical unit-local boundary, wall and internal D/M/P series cannot distinguish queueing from a station outage; independent operational-state and active-occupancy channels can, while a lumped busy-or-outage flag cannot. T33 proves that identical T21/T23/T24 trajectories and conserved cumulative cue dosing cannot separate stage-gated cue mistiming from intrinsic tissue-use impairment; neither time-resolved `cue_level` alone nor `lineage_maturation` alone resolves all three worlds, while paired observation does. T34 proves that identical T21/T23/T24 trajectories and conserved isotropic mean wall strain cannot distinguish loss of mechanical anisotropy, 90-degree principal-axis misorientation and mechanotransduction impairment; only paired signed biaxial wall strain and independent signed axis-polarity observation resolve all 6/6 world pairs. T35 closes T18 Competing Failure #3 by proving that conserved aggregate organ receipt, conserved apparent somatic mass and T24 three-channel trajectories separate 0/3 worlds across balanced perfusion, brain-sparing shunt redistribution and edema-masked hypoperfusion; primary-organ-only deficit floors exhibit brain-sparing false reassurance, single channels separate at most 2/3 pairs, and only paired branch-resolved (`primary_maturation`, `visceral_maturation`) plus `edema_fraction` observation resolves all 3/3 pairs. None of these addenda mutates T24/T25, all require calibration and leave every price null, and none makes any hardware-reliability, physical-capacity, biological, clinical or procurement claim or advances any gate. The pure verification rollup `measurement-ledger` consolidates all five receipt-backed bundles (`T25` plus `T32–T35`) into one 12-required / 13-insufficient unpriced measurement-capability ledger without introducing any new physics model (honoring Decision D24).

T36 (Decision D25), additive T37 (Decision D26), additive T38 (Decision D27), and additive T39 (Decision D28) are explicit exceptions to D24's stop-filter, not additional dimensionless observers: `ovine-partial-support-model` (T36) and `ovine-support-extensions-model` (T37: event-split `R_u(t)` resistance perturbation with RK4 knot pinning, conserved synthetic bicarbonate/buffer CO2 partitioning with monotonic bisection inversion, two-branch cerebral/visceral systemic split, and synthetic fetal shunt fraction `f_shunt`, reducing to T36 to `0.0` difference when zeroed) integrate synthetic dimensional ovine partial-support states with explicit units, conservation, piecewise analytic/refinement checks and fresh/relocated exact replay; `ovine-observability-model` (T38: 4 matched worlds proving exact IEEE 754 binary64 bulk confounding across `nominal_support` vs `isoresistance_redistribution` and `umbilical_bypass_shunt` vs `oxygenator_membrane_fouling`, separating 4/6 pairs on bulk/circuit-boundary channels, 5/6 with regional `DO2` or pre-remixing exchange alone, and 6/6 with both combined, plus an unpriced dimensional channel catalog with `price: null` and `procurement_authorized: false`); `ovine-handoff-compatibility-model` (T39: 4 settled-identity handoff worlds from event-split resistance steps, `O(h^4)` RK4-stage `cumulative_cerebral_do2_mL` quadrature, continuous Phase-2 integration across `[38.0, 40.5] s` with rebased conservation drift `<= 1e-12 mL`, explicit `phase_seam_projection_delta` counterfactual disclosure, exact binary64 post-settle identity across all 6 world pairs, and an unpriced handoff-channel ledger) imports T36/T37 strictly read-only and preserves T38 read-only byte-identical. `visualize-twin` publishes `dimensional_twin_3d_visualization` with unit-labeled axes, non-clinical notices, and T39-scoped monotonic `phase` validation for T36, T37, 4-trace T38, and 4-world T39 while keeping all 17 legacy dimensionless visualization kinds and T36/T37/T38 outputs byte-identical. Dimensionless fault benchmarks `benchmark-fault-detectors` ([FAULT_DETECTOR_BENCHMARK_QUALIFICATION_2026-12-08.md](FAULT_DETECTOR_BENCHMARK_QUALIFICATION_2026-12-08.md)) and `benchmark-alarm-persistence` ([ALARM_PERSISTENCE_QUALIFICATION_2026-12-08.md](ALARM_PERSISTENCE_QUALIFICATION_2026-12-08.md)) evaluate T29 detectors and 2- vs 3-sample AR(1) confirmation persistence strictly without modifying pinned `common_cause_fault.py`. Every parameter is invented; dimensional values do not establish measured ovine physiology, calibration, clinical relevance, human prediction or setpoints, and no biological or clinical gate advances. The pure verification rollup `dimensional-measurement-ledger` consolidates strictly verified `T36`–`T39` bundles into one phase-scoped unpriced dimensional channel ledger (preserving `arterial_pressure_mmHg` as transient-required during T39 handoff yet bulk-confounded during T38 steady-state and T39 post-settle phases, with `all_prices_null: true`, `procurement_authorized: false`, `clinical_setpoints: false`, and zero new physics models under Decision D24).

Decision **D29** (`2026-12-10`, Waves A–C) freezes further one-off `audit-*-source` paper-typo parsers, standalone `settlement-*` expansions outside explicit Integration Pulses, and additional binary64 observability counterexamples, and introduces living stdlib-only computational biophysics and empirical benchmark subpackages (`src/wombmodels/physics/`, `src/wombmodels/benchmarks/`, `src/wombmodels/engineering/`, cryptographically hashed recursively into every `receipt.json`) while keeping all `105` pre-existing tracked `config/program/roadmap.json` pins (`96` unique files) and `T01–T39` archived code untouched:
- **54-source `config/evidence.json` & Offline Gestation Coverage / Failure-Wall Atlas (`evidence-report`):** brings `config/evidence.json` to `54`-source parity with [EVIDENCE.md](EVIDENCE.md) (`review_tier: owner_reviewed_external_pending`, `5/5` human transition edges `not_reported`) and emits deterministic zero-network `gestation_atlas.svg`, `gestation_atlas.html`, and `sources.csv` mapping species intervals, failure walls, and the unbridged human Week 3 → Week 22 chasm.
- **Benchmark 2A (`placental-transport-benchmark`, `dimensional_placental_transport_benchmark`):** physically separated ex-vivo term human placental transport and partial-identifiability suite running on tracked Git datasets (zero `artifacts/` access by default, plus optional `--mathiesen` local extension): **2A-i** open-circuit single-pass drug-vs-antipyrine wash-in (`Faure Bardon 2020`, `912` rows, `n = 5` LMV + `n = 3` MBV, zero closed-circuit `Vf/Vm` ratios); **2A-ii** closed-circuit effective concentration-space `[1/min]` nested `M0/M1/M2` AICc/BIC + leave-one-placenta-out CV + `(Vm/Vf, K_tissue/k_loss)` profile-likelihood non-identifiability ridge bounded strictly to each study's declared protocol (`Mandelbrot 2019` `n = 5`, `Eliesen 2024` `n = 3` + no-placenta control, optional local `Mathiesen 2020` `n = 22` showing `11β-HSD2` cortisol metabolism and carbenoxolone inhibition); and **2A-iii** exact 4-part mass conservation (`Ashley 2022` `n = 5`, residual `0.00e+00 pmol/min/g <= 1e-12`, quantifying `3.88×–32.51×` naive maternal-loss bias).
- **Module 1B (`niche-relaxation-benchmark`, `dimensional_niche_relaxation_benchmark`):** pure-stdlib `SLS/Zener`, `2-mode Prony`, `KWW` stretched-exponential, and poroelastic (`tau ~ L^2/D`) constitutive stress-relaxation solvers with analytic and `O(h^4)` composite-Simpson finite `4 s` ramp Boltzmann convolution comparing observation-window truncation (`40 s` vs `1,000 s` hold) against diffusive length-scale scaling for `Guo 2026`'s `~8.4×` apparent shift, with clean-checkout synthetic ground-truth recovery (`4/4` BIC) and step-size convergence (`8.45e-14` Prony ramp error), plus optional `--guo-profile` local fit (`40-MG`, `40-MGN`, `40-MGT`, temporal block CV, `n = 1` curve/condition, raw non-monotonic jumps preserved, `CC BY-NC-ND 4.0` non-redistribution).
- **Wave C Module 2A (`avascular-diffusion-benchmark`, `dimensional_avascular_diffusion_benchmark`):** pure-stdlib 1D coupled 4-species (`O2`, `Glucose`, `Lactate`, `CO2`) conservative FVM reaction-diffusion & annular Krogh-cylinder PDE solver (`src/wombmodels/physics/reaction_diffusion.py`, `src/wombmodels/benchmarks/avascular_diffusion_audit.py`) with Michaelis–Menten + Pasteur/Crabtree glycolytic switching, exact steady-state carbon conservation (`< 1e-12`, verified to `5.29e-15` up to `R = 5,000 µm`), safeguarded Davenport algebraic pH closure (`beta_buf in {0.0, 0.5}`), Backward Euler / Crank–Nicolson transient solvers, and exact analytic verification (`0th`-order, `1st`-order sphere/cylinder, annular Krogh–Erlang, transient Fourier sphere). Strictly separates species/source comparators (zero cross-species pooling): mouse peri-implantation (`Bondarenko 2023`, clean-checkout published summary + opt-in `--bondarenko-dims` CSV across `26` embryos), mouse post-implantation (`Aguilera-Castrejon 2021`, all `216` tracked cells at actual `5 mbar` drum-interior pressure vs explicitly labeled counterfactual `6.5 psi` hyperbaric sensitivity showing `pH_bath 7.44 -> 7.27` respiratory acidosis at fixed `5% CO2`, plus strictly separated unreviewed preprint comparator `Lokshtanov 2026 bioRxiv`), and human `CS5–CS14` (`O'Rahilly & Müller 2010` + `Jauniaux 2000 PMID 11106583` `17.9 ± 6.9 mmHg` intervillous `pO2`, `5.5 mM` glucose, `0` tracked human morphometry files in Git).
- **Wave C Module 2B (`carbon-partitioning-benchmark`, `dimensional_carbon_partitioning_benchmark`):** pure-stdlib exact 16-state steady-state positional isotopomer TCA solver (with exact 10-orbit palindromic symmetry reduction and closed-loop stationary-row handling), `G6P` full-MID shuffling & `PPP` purine-routing diagnostics, exact divided-difference 3-compartment kinetic transfer ODE (destructive serial litter cohorts), and five quantitative identifiability proofs (`src/wombmodels/physics/metabolic_partitioning.py`, `src/wombmodels/benchmarks/carbon_partitioning_audit.py`) verified cleanly without consulting `artifacts/`: flux-scale invariance (`0.0`), turnover-vs-pool confounding (`0.0`), pre- vs post-AKGDH dilution confounding without Glutamate, Jacobi spectral conditioning of `J^T J` + 1D profile-likelihood bounds (`Cit+Glu+Suc+Mal` rank `5` vs `Cit+Mal` rank `3`), and synthetic recovery (`< 1e-4`) + MS1 positional-isomer & precursor-compartment nuisance bands. Opt-in `--solmonson-fig2` and `--solmonson-edfig5` ingest `Solmonson et al. (2022, Nature, CC BY 4.0)` workbooks through a bounded, DTD-rejecting, fail-closed OOXML reader (rejecting formula cells including shared-formula followers in raw measurement regions while auditing derived formula rows read-only without executing formulas). Retrospective software benchmarks only (`biological_validation_claim: false`, `clinical_setpoints: false`, `procurement_authorized: false`, `protocol_instruction: false`, `cross_species_pooling: false`, `0` gates moved).

The `habitat-interface` command is a synthetic cross-project contract. It reads one explicit-path JSON shaped like the habitat resource sandbox's site-comparison export and maps only declared dimensionless fields — per-site service fractions, reserve-crossing flags, shortfall ratios and invented atmosphere/thermal/maintenance crossing flags — into a station-level bookkeeping summary. It imports no habitat code, discovers no sibling repository and converts no units. No real coupling to a habitat model, shared scheduler, controller or biology is established; habitat atmosphere, thermal and maintenance ledgers remain invented schedules. The summary is not life-support validation, a culture-chamber specification or a safety case. Its input schema is `synthetic-habitat-support-interface-input/1`, and the open work is real coupling, validated habitat data and any biological interpretation.

The JSON summary lists each site's `attention_flags` and counts sites per flag. Overlapping flags describe the same scenario window. Their event times can differ. The Markdown report shows the full list alongside the primary support state.

The opt-in `habitat-stress-matrix` command consumes the same `synthetic-habitat-support-interface-input/1` contract (compatible with both independent and `shared_bus_coupled` site-comparison exports) and publishes a `dimensionless_habitat_multichannel_stress` bundle (`verify-bundle --strict`). It preserves every individual declared support channel per site, records explicit multi-channel failure counts (`active_failure_channel_count`, `active_failure_channels`, `coincident_ledger_crossings`, `service_gap`) without collapsing them into a readiness or safety score, and applies synthetic 1-station and 4-station contention bookkeeping multipliers (`dimensionless_bookkeeping_only`, never gestational or clinical). `examples/habitat_multichannel_stress_fixture.json` exercises nominal, single-channel, degraded-service, dual-channel and all-channel synthetic Earth/Moon/Mars stress cases. `examples/habitat_multichannel_missing_channel_fixture.json` adds the additive missing-channel case: a `missing_channels` declaration keeps an absent channel input as an explicit missing marker (distinct from zero, false or degraded) in the summary, CSV, REPORT and receipt metadata, an optional `channel_uncertainty` block carries each present channel's declared dimensionless uncertainty without extending it to missing channels, and a site missing `service_fraction` or `shortfall_ratio` receives no station-contention rows (the duty sweep refuses such sites rather than imputing).

The opt-in `habitat-duty-sweep` command consumes the same `synthetic-habitat-support-interface-input/1` contract through the same reader and validator and publishes a `dimensionless_habitat_duty_cycle_sweep` bundle (`verify-bundle --strict`). It reuses the existing stress-matrix site math and rescales declared dimensionless service fractions and shortfall ratios over an internal duty-fraction grid (0.25, 0.5, 0.75, 1.0) crossed with contention multipliers (1x, 2x, 4x), clamping every value to [0.0, 1.0]. Duty fractions and multipliers are invented sweep parameters, not measured station duty cycles, schedules or physical capacities; the bundle emits no readiness, safety or clinical score and no biological calibration.

The opt-in `habitat-occupancy-rollup` command consumes the same `synthetic-habitat-support-interface-input/1` contract and publishes a `dimensionless_habitat_occupancy_rollup` bundle (`verify-bundle --strict`). It rolls up the declared autonomy and occupancy ledger entries that the support-interface summary keeps as shape context only: per-site case counts, declared unmet totals, first-event hours, per-channel occupancy crossings and correlated multi-channel case sets. A ledger field an entry does not declare stays an explicit undeclared marker with the affected case indices — it is never imputed as zero, false, clear or nominal — and a declared total combines only the cases that declare it. `examples/habitat_occupancy_fixture.json` exercises nominal, single-channel, undeclared-field and correlated multi-channel synthetic cases, and [docs/CROSS_PROJECT_LINKS.md](docs/CROSS_PROJECT_LINKS.md) records the link-only cross-project context.

The opt-in `settlement-contribution` command runs the synthetic perfusion-interface and missing-channel rollup bridge (`src/wombmodels/settlement.py`) over `examples/habitat_occupancy_fixture.json` and `examples/habitat_farm_water_fixture.json` against the vendored `examples/settlement-001/scenario.json`, publishing the canonical `examples/settlement-001/contribution.json` (and optional `dimensionless_settlement_perfusion_bridge` bundle) with all dimensional settlement resources kept explicitly `not_assessed` (`null`), `BG-001..015` UNRESOLVED, `sustainability` `not_assessed`, and no readiness or clinical safety score; see [docs/settlement-001.md](docs/settlement-001.md).

The opt-in `settlement-multisite` command (`src/wombmodels/settlement_multisite.py`) runs `wombmodels.habitat_occupancy` over `examples/habitat_occupancy_fixture.json` and `examples/habitat_farm_water_fixture.json` against the vendored 7-site `examples/settlement-002/scenario.json`, publishing the canonical `examples/settlement-002/contribution.json` (`settlement-contribution/2`) and `examples/settlement-002/site-sensitivity-matrix.json` (7-site dimensionless gravity, power-outage, and atmosphere-outage boundary flags, preserving missing channels, undeclared ledger fields, declared uncertainties, unlinked `farm_water_handoff`, unmodeled reduced/microgravity fluid dynamics on Moon/Mars/orbital/satellite, and `not_applicable` on uncrewed `satellite-platform`, with all 9 dimensional resources `not_assessed` across all 7 sites, zero cross-site summation, and zero readiness percentages); see [docs/settlement-002.md](docs/settlement-002.md).

The opt-in `emit-settlement-003` command (`src/wombmodels/settlement_003.py`) validates the vendored `examples/settlement-003/scenario.json` (`settlement-operations-scenario/1`) via vendored `src/wombmodels/settlement_operations.py` and emits canonical `examples/settlement-003/operations-contribution.json` (`operations-contribution/1`, zone `neonatal-support-research`) with synthetic dimensionless in-silico twin-sweep (`S0_software_only`) and parameter-boundary/assumption-audit (`S3_crew_judgement_only`) tasks, empty `capabilities: []`, and `in_silico_model` longevity links under `organ_replacement_or_perfusion` / `altered_intercellular_communication` (dimensionless mathematical modeling only; no clinical, neonatal, medical-device, or biological readiness claimed); see [docs/settlement-003.md](docs/settlement-003.md).

The opt-in `emit-settlement-004` command (`src/wombmodels/settlement_004.py`) validates the vendored `examples/settlement-004/scenario.json` (`settlement-operations-scenario/2`) via vendored `src/wombmodels/settlement_004_contract.py` and emits canonical `examples/settlement-004/operations-contribution.json` (`operations-contribution/2`, zone `neonatal-support-research`), extending both synthetic dimensionless tasks across the 6 enclosed habitats plus `deep-space-ship` (purely dimensionless zero-g buoyancy-free boundary-exchange assumption comparisons, `capabilities: []`) and grading both `in_silico_model` longevity links as `evidence_depth: "in_silico_or_synthetic_only"` (dimensionless mathematical modeling only; no clinical, neonatal, medical-device, flight, or biological readiness claimed); see [docs/settlement-004.md](docs/settlement-004.md).

The opt-in `emit-settlement-005` command (`src/wombmodels/settlement_005.py`) validates the vendored `examples/settlement-005/scenario.json` (`settlement-operations-scenario/3`) via vendored `src/wombmodels/settlement_005_contract.py` and emits canonical `examples/settlement-005/operations-contribution.json` (`operations-contribution/3`, zone `neonatal-support-research`), adding an `S0_software_only` microgravity multi-unit contention and sensor-failover observability task across `orbital-station` and `deep-space-ship` (backed by `src/wombmodels/multi_unit_contention.py` and `src/wombmodels/sensor_failover.py`, `capabilities: []`), linking only active `settlement-005` repositories (`bioprinting-workbench`, `habitat-resource-sandbox`, `regen-workbench`, `uniStemCourseSimulators`), keeping both longevity links strictly on `altered_intercellular_communication` (`evidence_depth: "in_silico_or_synthetic_only"`, `owner_review_status: "not_applicable_synthetic_or_curriculum"`), and explicitly excluding developmental/acute-cannulation candidate intakes from aging-hallmark claims (dimensionless mathematical modeling only; no clinical, neonatal, IVF, medical-device, flight, or biological readiness claimed); see [docs/settlement-005.md](docs/settlement-005.md).

The opt-in `emit-settlement-006` command (and module CLI `PYTHONPATH=src python3 -B -m wombmodels.settlement_006 emit|check`, `src/wombmodels/settlement_006.py`) validates the vendored `examples/settlement-006/scenario.json` (`settlement-operations-scenario/4`) via vendored `src/wombmodels/settlement_006_contract.py` and evaluates the vendored 20-scenario 6-habitat + satellite electrical bus-closure handoff (`examples/settlement-006/habitat-bus-closure-input.json`) using `habitat_interface`, `habitat_stress`, `multi_unit_contention`, and `sensor_failover`, emitting canonical `examples/settlement-006/habitat-bus-closure-audit.json` (`dimensionless-habitat-bus-closure-audit/1`) and `examples/settlement-006/operations-contribution.json` (`operations-contribution/4`, zone `neonatal-support-research`, `capabilities: []`, both longevity links strictly on `altered_intercellular_communication` with `evidence_depth: "in_silico_or_synthetic_only"` and `owner_review_status: "not_applicable_synthetic_or_curriculum"`, developmental/acute-cannulation candidate intakes excluded from aging-hallmark claims, and zero biological, gestational, clinical, flight, or life-support readiness claimed); see [docs/settlement-006.md](docs/settlement-006.md).

The opt-in `emit-settlement-007` command (and module CLI `PYTHONPATH=src python3 -B -m wombmodels.settlement_007 emit|check`, `src/wombmodels/settlement_007.py`) validates the vendored `examples/settlement-007/scenario.json` (`settlement-operations-scenario/5`) via vendored `src/wombmodels/settlement_007_contract.py` and evaluates the vendored 28-scenario Moon/Mars transient bus-switching handoff (`examples/settlement-007/transient-bus-input.json`, preserving present-channel `channel_uncertainty` and 2 explicit `missing_channels` telemetry-dropout scenarios with zero imputation) using `habitat_interface` and `habitat_stress`, paired with bounded dimensionless `sensor_failover` hysteresis/multi-outage sensitivity (`3 × 3 × 3 = 27` cells demonstrating permanent latching without recovery hysteresis) and `multi_unit_contention` reserve-capacity sweeps (`6` cases), emitting canonical `examples/settlement-007/transient-bus-failover-hysteresis-audit.json` (`dimensionless-transient-bus-failover-hysteresis-audit/1`, with dynamically computed `key_findings`) and `examples/settlement-007/operations-contribution.json` (`operations-contribution/5`, zone `neonatal-support-research`, `capabilities: []`, both longevity links strictly on `altered_intercellular_communication` with `evidence_depth: "in_silico_or_synthetic_only"` and `owner_review_status: "not_applicable_synthetic_or_curriculum"`, developmental/acute-cannulation candidate intakes excluded from aging-hallmark claims, and zero biological, gestational, clinical, flight, or life-support readiness claimed); see [docs/settlement-007.md](docs/settlement-007.md).

The schematics render with `python -m wombmodels.schematics --config <layout.json> --out <new-dir>`. `platform-requirements-model` consumes an `acquisition-spec-model` bundle through `--spec`. [The sequencing challenge](T05_SEQUENCING_CHALLENGE_2026-10-17.md) records why independent-reviewer recruitment was deferred behind this work, and [PROGRAM_STATUS.md](PROGRAM_STATUS.md) holds the task states.

Acquisition plans qualify each channel at the first post-handoff where every variant pair separates simultaneously. Each channel's resolution and unit counts use that observation; the full sampling plan extends through the latest selected handoff. Reports distinguish partial discrimination from no discrimination, retain failed seeded confirmations, and treat a multiplier floor as not applicable when reference noise is zero. These are fixture-specific observation plans; joint-channel and longitudinal alternatives remain unassessed.

The [numerical qualification](NUMERICAL_INTEGRATION_QUALIFICATION_2026-10-22.md) corrects substep clocks, integrates shortened terminal intervals, and splits twin integration at outages and reserve exhaustion. The wall subcycles independently using a stiffness/viscosity bound; coupled and uncoupled fluidic results remain exactly equal. Independent analytic solutions and refinement checks cover the repaired cases. Stability guards and passing examples do not establish accuracy for every allowed configuration.

### Command reference

The `wombmodels` command has one subcommand per row. Fixture-driven commands run from a fresh clone. The `audit-*` commands verify a published source file against a pinned SHA-256; this repository does not redistribute those files.

| Command | What it does | Input |
| --- | --- | --- |
| `evidence-report` | Validate and report the 54-source reviewed evidence ledger (`config/evidence.json`) and emit the offline zero-network Species × Stage Coverage & Failure-Wall Atlas (`gestation_atlas.svg`, `gestation_atlas.html`, `sources.csv`) | `config/evidence.json` |
| `validate-observations` | Validate source-linked developmental observations and preserve exact-unit groups | a dataset card, e.g. `examples/observation_intake_fixture.json` or `config/observations/`; `--source-root` hashes local source files |
| `audit-mouse-length-splits` | Compare middle group means with linear interpolation on each mouse length axis. Optional `--workbook` checks every value against Panel e. | [Mouse length data and results](AGUILERA_CASTREJON_2021_E11_HANDOFF_2026-10-10.md#candidate-holdout-audit) |
| `validate-phenotypes` | Audit individual phenotype coverage, exclusions and experiment/source hierarchy; no effect estimation | a dataset card, e.g. `examples/phenotype_intake_fixture.json` |
| `audit-hori-source` | Audit the pinned Hori 2024 Figure 5G workbook offline; no model fit | a pinned published workbook (not redistributed here) |
| `audit-fattahi-source` | Audit pinned Figure 2 functional readouts offline; no pairing or model fit | a pinned published workbook (not redistributed here) |
| `collection-accounting` | Construct dimensionless concentration/inventory/collection ambiguities; no biological fit | `examples/collection_accounting_fixture.json` |
| `audit-roelofsen-source` | Recover pinned embedded native Prism CSV tables offline; no saved analysis or model fit | a pinned published supplement (not redistributed here) |
| `audit-mathiesen-source` | Audit pinned human placental perfusion concentrations offline; preserve time, run mapping and source-validity windows without fitting | a pinned published article, workbook and three tables (not redistributed here) |
| `audit-guo-source` | Audit pinned niche mechanical/profile cells and candidate developmental percentages; no fit or pairing | a pinned published workbook (not redistributed here) |
| `audit-yolk-sac-source` | Audit pinned mouse yolk-sac readout cells and source timing; no unit inference or fit | a pinned published workbook (not redistributed here) |
| `audit-boundary-source` | Audit pinned native boundary/growth source CSV linkage offline; no biological identity inference or fit | a pinned published CSV archive (not redistributed here) |
| `audit-crest-linkage` | Audit pinned early-interface sample pools and annotation labels offline; no phenotype fit | a pinned published SDRF table and code archive (not redistributed here) |
| `audit-kosaka-source` | Audit pinned Kosaka et al. 2025 (PMC13608272) EXTEND heparin-free JATS XML (107 cells, Tables 1–4) offline; no model fit | a pinned Europe PMC JATS XML (not redistributed here; CC BY-NC-ND 4.0) |
| `audit-minns-source` | Audit pinned Minns et al. 2026 (PMC13669406) fetal-sheep MRI hyperoxia/shunting JATS XML (28 Table 1 cells) offline; no model fit | a pinned Europe PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-machrafi-source` | Audit pinned Machrafi et al. 2026 (PMC13607996 + S4.xlsx) N=88 first-trimester human paired umbilical-vein Doppler dataset and H43 formula-defect check offline; no model fit | a pinned Europe PMC JATS XML and S4.xlsx workbook (not redistributed here; CC BY 4.0) |
| `audit-loza-source` | Audit pinned Loza et al. 2026 (PMC13505339) n=5 individual term human ex-vivo placental perfusion Table 1 (30 cells, 7->5+2 disposition, maternal sampling asymmetry) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY-NC 4.0) |
| `audit-castaldi-source` | Audit pinned Castaldi et al. 2025 (PMC12696492) CHOP EXTEND ovine umbilical cord-traction JATS XML (56 Table 1 cells, N=3 lambs / 29 trials, 95% CI vs range and p-value/ANOVA catches) offline; no model fit | a pinned Europe PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-schoenmakers-source` | Audit pinned Schoenmakers et al. 2025 (PMC12304831) betamethasone in-vivo/ex-vivo human placental perfusion JATS XML (354 cells across Tables 1–3, Table 1 BMI row-sum/max-range contradictions, 0/4 eoPE perfused) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY-NC 4.0) |
| `audit-bryant-source` | Audit pinned Bryant et al. 2025 (PMC12817888) pritelivir bidirectional human placental perfusion JATS XML (198 cells across Tables 1–3, denominator cascade, triple AAG n contradiction, swapped footnotes, 4h viability decay & 36% tissue sequestration) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY-NC-ND 4.0) |
| `audit-baldauf-source` | Audit pinned Baldauf et al. 2026 (PMC13672080) human 3rd-trimester fetal brain MRI & placental pathology JATS XML (282 cells across Tables 1–3, 15 dropped-decimal Table 3 betas, Discussion-vs-Results interaction inversion, 100% single-site control confounding) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-canga-source` | Audit pinned Canga et al. 2026 (PMC13409101) human intrahepatic umbilical-portal venous anastomosis & late-onset FGR JATS XML (334 cells across Tables 1–5, Table 3 BMI Q3=39.43 anomaly, Table 5 case-control margin fallacy, binary MWU footnotes, unblinded operator) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-hoyos-banchon-source` | Audit pinned Hoyos Banchon et al. 2025 (PMC12583208) ex vivo human umbilical cord ECMO cannulation JATS XML (120 Table 1 cells, 15 cords, exact ΔpV+ΔpA additivity, VA vs VAA resistance split, 67→15→5 all-start attrition, Cord #11 failed pressure, 2.5 vs 2.45 min discrepancy) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-naseh-source` | Audit pinned Naseh et al. 2026 (PMC13221281) 22–23 wk human periviable ETT & umbilical access JATS XML (155 cells across Tables 1–4, Table 2 survivor 36!=39 & BPD 4(5) vs Table 4 NA* contradictions, surgical NEC hidden denominator, misplaced `<thead>`, 90% initial UVC malposition) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-cao-source` | Audit pinned Cao et al. (2025, PMC12137034) CHOP EXTEND incremental circuit-resistance clamping JATS XML (81 Table 1 cells, N=7 lambs, exact 5-row mean±SD reconciliation, post-selection denominator & Day 1–2/0-of-7-at-28d deviations, T35 RVCO/CCO drop vs flat HR & MCA PI, omitted Table S1/S2 docx, Vitara COI) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-jernej-source` | Audit pinned Jernej et al. (2026, PMC12956549) <=600 g SGA vs AGA human outcomes JATS XML (252 cells across Tables 1–3, 7 forensic catches: FGR 38>37 impossibility, 14 denominator mismatches incl. +6.0 pp AGA BPD, 1:1 sex discordance, Table 3 German mean±SD vs US median(IQR) +15-pt shift, CP rounding, missing Table S1, 501–600 g weight-vs-GA paradox) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-binder-source` | Audit pinned Binder et al. (2025/2026, PMC13524817) extremely preterm FFM/FM & 1–3 yr Bayley-III JATS XML (273 cells across Tables 1–3, 14 forensic catches: 139→105 cascade, Tab1 gram/media typos, smoking-gun mean-CI vs median-IQR mislabeling, Tab2 impossible `-0.5 (-1.3, -1.0)`, 72% vs 72(69), SNAPPE-II vs SNAP-II, Bayley <85 contradiction, Tab3 prose inversions, 11/45 Fisher-z flags, ~26–32% change-score missingness) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-wu-source` | Audit pinned Wu et al. (2026, PMC13605464) longitudinal left-MCA Doppler reference JATS XML (227 cells across Tables 1–3 & A1–A2, 6 forensic catches: undisclosed 194→190 weight-stratum drop, Results-vs-Table-A1 GEE shifts + comma-decimal EDV clone, asymmetric PSV CI, degenerate RI CIs, 37–38 wk +0.091 ratio-of-means RI outlier with Jensen's-inequality caveat, observation-level selection tension & Forster EDV check) offline; no model fit | a pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-heyer-2024-source` | Audit pinned Heyer et al. (2024, PMC11306982) RWTH Aachen LFC volume-adjustable artificial womb benchtop JATS XML (188 cells across Tables 1–4, 10 forensic catches: GA 25→26 CRL 233→232 mm inversion, 7.0 vs 6.8 L & 10.0 vs 6.2 L contradictions, UV-C 15-min shutoff 1.94× bypass & CSTR short-circuit, EMPIGEN BB dialyzer side swap, unclosed `27.03 (0.40`, Table 4 T/P drifts vs Abstract, R1 95.5% / `ASS` typo & 90% coverage, 10 vendor/editorial typos) offline; no model fit | a pinned Europe PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-heyer-2025-source` | Audit pinned Heyer et al. (2025, PMC12417390) RWTH Aachen human neonatal vs porcine DP3 blood-pump hemolysis JATS XML (33 Table 1 cells, 9 forensic catches: Welch 1-tail `p = 0.03037` vs 2-tail `p = 0.06073` & Student 2-tail `p = 0.07804`, contradictory porcine exclusion accounts, Eq. 1 denominator `× 1000` unit error, 9.1% unreplaced draw depletion, unequal 2-circuit averaging & 3/9 missing neonatal static refs, additive asymmetry, nucleated-RBC & ASTM 1843 errors, 110 vs 100 mmHg & `Stadt` typos) offline; no model fit | a pinned Europe PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-nanog-embryo-source` | Audit pinned Bower et al. (2026, Nature, PMC13716833) human NANOG ABE8e base-editing JATS XML + MOESM9 (178 cells) / MOESM10 (17,959 cells) / MOESM16 (111 cells) offline (8 forensic catches: all 5 Fig. 1e–i count panels two-tailed `p > 0.05` incl. NANOG+ `p = 0.0657`, Control #5 `0/0 → 0%/0%` 6.2× / 2.6× Welch-p distortion, Methods Student/SD vs Fig. 1 Welch/SEM contradiction & `primitive ectoderm` typo, Ext. Data Fig. 3i vs 4c misnumbering & verbatim off-target duplication, 58 unassigned DAPI nuclei, mosaicism/lysis attrition, Fig. 2e RNA off-target mean deltas) offline; no model fit | pinned Europe PMC JATS XML and MOESM9/10/16 workbooks (not redistributed here; CC BY 4.0) |
| `audit-bioprinted-trophoblast-source` | Audit pinned Richards et al. (2025, Nat Commun, PMC12432263) bioprinted ACH-3P/CT29 trophoblast organoid JATS XML + 29-sheet MOESM8 workbook (1,442 cells, 8 forensic catches: hard Fig. 4d `0.8025` vs Fig. 4e `0.6765` [`-15.7%`] Metformin mismatch, 11 `log2(5000)` zero-variance LOD floor cells in Fig. 3d, Fig. 1f vs Supp. Fig. 1g `-1` offsets & Day 1 zeros, `n = 1` panels & cross-figure reuse, ACH-3P choriocarcinoma hybrid vs CT29 growth restriction, Fig. 6d inverted efficiency formula, viability drop & typos) offline; no model fit | pinned Europe PMC JATS XML and MOESM8 workbook (not redistributed here; CC BY 4.0) |
| `audit-cohen-source` | Audit pinned Cohen et al. (2024, Sci Rep, PMC11582712) CHOP EXTEND preterm lamb brain RNA-seq JATS XML (134 cells across Tables 1–2, 4/5 F vs 0/2 F sex imbalance, 2/5 fatal sepsis/sildenafil-transfusion adverse events, 1.80× cannulation weight span, 65 basal-ganglia DEGs vs Late controls, `H4`/`#2933` cerebellum drop leaving `n = 1` early control) plus optional `GSE275228` SOFT / `PRJNA1149839` ENA / STAR counts (3-region L1 distances) offline; no model fit | pinned NCBI PMC JATS XML and optional GEO/ENA/STAR raw files (not redistributed here; CC BY-NC-ND 4.0) |
| `audit-villanueva-source` | Audit pinned Villanueva-Baxarias et al. (2025, PLOS Comput Biol, PMC12124859) fetal CoA Doppler JATS XML (68 Table 1 cells, `5-min Apgar < 7` Yates χ² `p = 0.896` vs exact Fisher `p = 0.4375`, unused `mm` footnote, in-sample Fig. 2) plus optional `Dataset_S2.csv` (28 duplicate timestamps, 56/56 LOPO phase-template wins) and Roberts 2020 `MOESM10` (`Figure 6c` header permutation) offline; no model fit | pinned NCBI PMC JATS XML and optional `Dataset_S2.csv` / Roberts `MOESM10` XLSX (not redistributed here; CC BY 4.0) |
| `audit-morrison-source` | Audit pinned Morrison et al. (2026, Neonatology, PMC13252918) fetal-sheep tadalafil MRI JATS XML (45 Table 1 cells, `n = 9`, figure-only PC-MRI/T2-oximetry flows, anesthesia-alone pH `7.372 → 7.301` acidosis, TAD `PaCO2`/`Lactate` elevation, T35/T38 redistribution motivation, 4 XML defects incl. `\u200b` and `"PaCo2"`) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY-NC 4.0) |
| `audit-heyer-2026-source` | Audit pinned Heyer et al. (2026, Front Bioeng Biotechnol, PMC13593832) RWTH Aachen ex-vivo human umbilical cord hemolysis JATS XML (12 Table 1 cells, undisclosed pre-selection harvest count, `2/7` hematoma exclusions leaving `n = 5`/`df = 3`, exact `df = 3` Pearson `r` two-tailed p-values `0.6629–0.9542`, external `DataSheet1.pdf` pressure series, `5 × 1 mL` draws, `5/14` constrictions, duplicate `<sec>` heading) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-erlich-source` | Audit pinned Erlich et al. (2019, Sci Adv, PMC6469945) human placental terminal-villus Table 1 JATS XML (25 cells, single term cesarean placenta confocal microscopy, 100 vs 30 mmHg fixation-pressure 8.00× R/η confounding, L/Lc rounding discrepancies) plus optional Figshare v2 binary STLs (`Specimen1_Vasculature.stl` 151,754 facets / 6 zero-area degenerate triangles; `Specimen1_Villi.stl` 36,954 facets) offline; no model fit | pinned NCBI PMC JATS XML and optional Figshare v2 STLs (not redistributed here; CC BY 4.0) |
| `audit-charest-pekeski-source` | Audit pinned Charest-Pekeski et al. (2022, Front Physiol, PMC9356302) preterm Yucatan miniature pig pumped vs pumpless AP JATS XML (183 cells across Tables 1–2, Table 1 `390–890` vs Table 2 `390–820 g` max-weight contradiction, `791.22` vs `792` post-weight rounding, `13/89` total / `13/32` cannulated attrition, hydrops-confounded `+696 g` weight gain, `0/13` planned survival) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-de-boer-source` | Audit pinned de Boer et al. (2025, BJOG, PMC12411662) Dutch TINY-3 AAPT trial-design qualitative JATS XML (164 cells across Tables 1–3, Abstract `15` vs Table 2 `18` parents contradiction, footnote `a` double arithmetic error & `"birthincludes"` typo, four unlabeled Table 2 denominators `18/15/17/12`, `82.6%` female HCP / `41.2%` >26 wk delivery skew) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-kurimoto-source` | Audit pinned Kurimoto et al. (2025, Front Pediatr, PMC12571632) 22–23 wk periviable NICU survival JATS XML (268 cells across Tables 1–2, `187 -> 185` active-resuscitation selection, `22 wk` `66.7%` > `23 wk` `64.8%` parity, `11/185` missing fetal presentation, `NRFS` Fisher `p = 0.5773` vs `0.67`, `EPV = 6.4` multivariable model, unlabeled Apgar 5-min `OR = 1.3`, `"Ritdrine"` typo & IQR-as-range mislabeling) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-blauvelt-source` | Audit pinned Blauvelt, Roy et al. (2025, Bioeng Transl Med, PMC12478335) UCSF silicon-membrane microfluidic oxygenator JATS XML + `DATA S1` DOCX (`97` literal cells across Tables S1–S5, adult `~70 kg` post-hemodialysis pig gas exchange vs neonatal `~4 kg` glass-PDMS mock hemocompatibility contradiction, Table S1 `67–133` vs `66–114 mL/min` flow mismatch, Gen 2 missing O2/CO2/pressure-drop targets, `2.48×` Table S4 delta-sO2 drop, `0` MATLAB `.m` files, Table S5 Barrer diffusivity mislabel, Eq. (1) missing `T/P`, `<1 h` pressure-port clotting & Vitara COI) offline; no model fit | pinned NCBI PMC JATS XML and `BTM2-10-e70037-s001.docx` (not redistributed here; CC BY 4.0) |
| `audit-yu-2026-source` | Audit pinned Yu et al. (2026, Nat Commun, PMC13752276) mouse metabolically reprogrammed blastoids JATS XML + `MOESM5/6/7` (`2,516` cells) + optional bounded `MOESM9` (`5.18 MB` ZIP / `273,390` Source Data 1 cells; strictly `Mus musculus` G1/G2 scope with Day-5 resorption, XML `NaB` `Tocris 6070` vs `MOESM7` `Sigma-Aldrich B5887`, `4` duplicate `MOESM5` genes, `79.1%`/`87.8%` non-significant `MOESM6` GO FDR, `79/290` `Nanog+ + Cdx2+ > DAPI`, `Fig 1d`/`fig S2d` mixing & `52.05%` PC drop, non-significant `Fig 8b` decidua transfer `p = 0.2485`, `Fig 5f`->`5e` panel shift) offline; no model fit | pinned NCBI PMC JATS XML and `MOESM5/6/7` workbooks + optional `MOESM9` ZIP (not redistributed here; CC BY-NC-ND 4.0) |
| `audit-schubert-source` | Audit pinned Schubert et al. (2026, Pediatr Res, PMC13672049) RWTH Aachen A-Maze-Ox porcine-blood benchtop hardware JATS XML (`77` literal Table 1 cells, `"45.4 mmHg pressure loss at 190 mmHg"` flow-unit typo, solved Table 1 `55.82`/`59.04` vs text `55.96`/`59.19` OT target & `82%` sO2 contradiction, `SC->DC` `+57.10%` vs `+57.06%`, `2/10` ISO 7199 deviations & `46.71 mmHg` inlet `pO2 > 31 mmHg` UV target mislabeled `"arterial"`, cross-GA hemodilution, duplicate Fig. 4 caption & `n = 1` bench scope) offline; no model fit | pinned NCBI PMC JATS XML (not redistributed here; CC BY 4.0) |
| `audit-inventory` | Deterministic read-only 90-day audit rollup (`v5`) validating all tracked observation cards, source inventories, perfusion manifests, `config/evidence.json`, `EVIDENCE.md` clean single-table hygiene, `DOCUMENT_MAP.md` coverage, tracked `roadmap.json` SHA-256 pins, biological/clinical gate non-advancement, pure structural/DAG `roadmap.json` integrity (incl. `assessment_date >= max(decision_log[*].date)`), `schemas/*.json` 1:1 runtime enum parity, all tracked internal refs across `source_inventories` + `perfusion_observations`, expanded 22-extension all-top-level-directory non-redistribution, root + `docs/*.md` + `config/program/README.md` Markdown relative links & `#anchor` slugs, `README.md` CLI parity, and ISO 26324 normalized cross-surface DOI/PMCID counts without consulting `artifacts/` | tracked repository root (`--root .`) |
| `placental-transport-benchmark` | Run Benchmark 2A (D29): physically separated ex-vivo term human placental transport & partial-identifiability suite — 2A-i open-circuit paired drug-vs-antipyrine wash-in (`Faure Bardon 2020`, `912` rows, zero closed-circuit `Vf/Vm`), 2A-ii closed-circuit concentration-space `M0/M1/M2` AICc/BIC + LOPO-CV + `(Vm/Vf, K_tissue/k_loss)` profile-likelihood ridge (`Mandelbrot 2019`, `Eliesen 2024` + no-placenta control, optional `--mathiesen` local extension), and 2A-iii exact 4-part mass balance (`Ashley 2022`, `<= 1e-12`); retrospective benchmark only, no biological validation or clinical setpoints | tracked repository root (`--root .`); optional `--mathiesen <cell_observations.csv>` (produced by `audit-mathiesen-source`) |
| `niche-relaxation-benchmark` | Run Module 1B (D29): pure-stdlib viscoelastic (`SLS/Zener`, `2-mode Prony`, `KWW`) and poroelastic (`tau ~ L^2/D`) niche stress-relaxation mechanics + finite `4 s` ramp Boltzmann convolution comparing observation-window truncation (`40 s` vs `1,000 s`) against poroelastic length-scale scaling for `Guo 2026` (`~8x` shift), with clean-checkout synthetic recovery & step-size convergence plus optional `--guo-profile` local fit (`40-MG`, `40-MGN`, `40-MGT`, temporal block CV, `CC BY-NC-ND 4.0` non-redistribution); retrospective benchmark only, no biological validation or embryo-culture instructions | clean-checkout synthetic/scaling mode (no file required; optional `--root .` for D29 CLI parity); optional `--guo-profile <profile_cells.csv>` (produced by `audit-guo-source`) |
| `avascular-diffusion-benchmark` | Run Wave C Module 2A (D29): pure-stdlib 1D coupled 4-species (`O2`, `Glc`, `Lac`, `CO2`) conservative FVM reaction-diffusion & annular Krogh-cylinder PDE with safeguarded Davenport pH (`beta_buf in {0.0, 0.5}`), exact carbon conservation (`< 1e-12`), analytic verification, and species-separated morphometry comparators (`Bondarenko 2023`, `Aguilera-Castrejon 2021` `216` tracked cells at `5 mbar` drum pressure vs counterfactual `6.5 psi` sensitivity, strictly separated unreviewed preprint `Lokshtanov 2026 bioRxiv`, and human `CS5–CS14` `O'Rahilly & Müller 2010` + `Jauniaux 2000 PMID 11106583`); retrospective benchmark only, no biological validation or clinical setpoints | tracked repository root (`--root .`); optional `--bondarenko-dims <artifacts/source-mapping-2026-10-09/bondarenko-figure1-embryo-dimensions.csv>` (local artifact extracted from the `Bondarenko 2023` `EMBO J` 42(17):e113280, PMC10476174, CC BY 4.0 Figure 1 source-data ZIP; SHA-256 `eddfb965459e5238196b893a0b465cb69fb6d7a34e01797d6bfebe3bd9c3d0d4`; gitignored/not redistributed; the flag is optional and clean-checkout mode needs no file) |
| `carbon-partitioning-benchmark` | Run Wave C Module 2B (D29): pure-stdlib exact 16-state steady-state positional isotopomer TCA solver, `G6P` full-MID shuffling & `PPP` purine routing, exact divided-difference 3-compartment kinetic transfer ODE, five clean-checkout mathematical identifiability proofs (flux scale, turnover/pool, pre- vs post-AKGDH, Jacobi `J^T J` spectral conditioning + 1D profile bounds, synthetic recovery + MS1 positional/precursor nuisance bands), and bounded fail-closed OOXML reader for optional `Solmonson 2022` `MOESM5`/`MOESM10` workbooks (read-only derived formula audit, zero formula execution); retrospective benchmark only, no biological validation or clinical setpoints | tracked repository root (`--root .`); clean-checkout identifiability mode needs no file; optional `--solmonson-fig2 <artifacts/midgestation-frontier-2026-10-09/solmonson-source-fig2.xlsx>` (`MOESM5`, SHA-256 `bdb58efd7ff814b09fa27838585dd166be7f7d12960fdc996829c580cf57feac`) and/or `--solmonson-edfig5 <artifacts/midgestation-frontier-2026-10-09/solmonson-source-edfig5.xlsx>` (`MOESM10`, SHA-256 `3bb144e1aab46b649e61b06ba7b0d1a1f2d0a32eb44ff6864cbbffa537673377`), local workbooks from `Solmonson 2022` Nature 604:349–353, CC BY 4.0, gitignored/not redistributed |
| `ap-oxygenator-benchmark` | Run Wave D Module 3A (D29): pure-stdlib Artificial Placenta gas-exchange (`NTU-ε` + 1D axial RK4 ODE with strictly species-separated `HbF` vs adult porcine/bovine Hill+Bohr O2 and Davenport+Haldane CO2 dissociation), laminar umbilical-cannulation hydraulics (`VA` vs `VAA`, `3,343.3 g` term vs `536 g` periviable allometric `d^-4` scaling wall), power-law wall-shear hemolysis envelope (`Giersiepen 1990`, `Heuser-Opitz 1980`, `Zhang 2011`) + exact ASTM F1841 `NIH` audit, and multi-objective Pareto design frontiers on tracked anchors (`Schubert 2026`, `Omecinski 2023`, `Assali 1960`, `Bonds 1986`; qualitative-only `Weiner 1992` explicitly excluded) plus optional DTD/entity-safe local XML/DOCX forensic extensions; engineering benchmark only, no biological validation, clinical setpoints, or procurement authorization | tracked repository root (`--root .`, auto-detects package root); optional `--hoyos-xml`, `--blauvelt-xml`, `--blauvelt-docx`, `--schubert-xml`, `--heyer2025-xml`, `--heyer2026-xml` pointing to locally pinned gitignored `artifacts/` files (never auto-read) |
| `causal-state-estimation-benchmark` | Run Wave D Module 3B (D29): pure-stdlib continuous-discrete EKF (Joseph-form covariance stabilization) & Wan–van der Merwe scaled UKF with sensor-dropout masks, exact 4-regime Fisher Information Matrix (`FIM`) rank progression (`2 -> 3 / 3 -> 4`) & Cramér–Rao Lower Bound (`CRLB`) over read-only `T37`/`T38` 10-state ovine partial-support dynamics, fail-closed rejection of cross-sectional/endpoint-only observation tables (`Peers 2024`, `Usuda 2023`, `Church 2018`, `Ollivier 2026`), and real retrospective time-series filtering on tracked `Eliesen 2024` (`n = 3`) & `Mandelbrot 2019` (`n = 5`) plus optional local `Mathiesen 2020` and `Villanueva-Baxarias 2025 Dataset_S2.csv` (`56` Doppler traces, preserving `28` exact `dt == 0.0` duplicate timestamps); engineering observability benchmark only, `oracle_ground_truth_available_in_deployment = False`, no biological validation or clinical setpoints | tracked repository root (`--root .`, auto-detects package root); optional `--mathiesen <cell_observations.csv>` and `--villanueva-s2 <Dataset_S2.csv>` pointing to locally pinned gitignored `artifacts/` files (never auto-read) |
| `transport-identifiability` | Construct dimensionless core-only and equilibrium observation ambiguities; no empirical fit | `examples/transport_identifiability_fixture.json` |
| `growth-scaling-model` | Run the dimensionless growth-paced capacity-scaling exchange fixture; no empirical fit | `examples/growth_scaling_fixture.json` |
| `growth-mechanics-model` | Run the dimensionless growth-accommodation wall fixture; no empirical fit | `examples/growth_mechanics_fixture.json` |
| `mechanical-twin-model` | Run the dimensionless coupled mechanical twin; no empirical fit | `examples/mechanical_twin_fixture.json` |
| `reciprocal-twin-model` | Test dimensionless damage-gated wall-to-fluidic bulk leakage; no empirical fit | `examples/reciprocal_twin_fixture.json` |
| `sensor-failover-model` | Test independent-sensor disagreement and frozen-supplement fallback; no hardware alarm qualification | `examples/sensor_failover_fixture.json` |
| `common-cause-fault-model` | Run the T29 common-cause sensor reference and supplement-actuator fault twin experiment. | `examples/common_cause_fault_fixture.json` |
| `benchmark-fault-detectors` | Run the dimensionless held-out onset-schedule, shared control-calibrated (`--calibrate-thresholds`), and separate actuator-threshold (`--compare-actuator-thresholds`) fault-detector benchmark over T29 detectors; software benchmark only, no hardware alarm certification | `examples/common_cause_fault_fixture.json` |
| `benchmark-alarm-persistence` | Run the dimensionless 2-sample vs 3-sample actuator-alarm confirmation and stationary Gaussian AR(1) meter-noise persistence benchmark (`rho in {0.0, 0.5, 0.9}`, durations `{0.5, 1.0, 3.0}` dimensionless units, in-memory `4x` separate-actuator fit); software benchmark only, no hardware alarm certification | `examples/common_cause_fault_fixture.json` |
| `multi-unit-contention-model` | Two-unit shared-reservoir contention experiment; tests cross-unit fault propagation through a shared resource | `examples/multi_unit_contention_fixture.json` |
| `transition-demand-model` | Two-unit transition demand and shared-station contention experiment; tests simultaneous transition demand, outage-correlated delay and stage overshoot | `examples/transition_demand_fixture.json` |
| `station-observability-model` | Delay-matched queue-versus-outage counterexample; requires independent station state and occupancy, not a lumped unavailable flag | `examples/station_observability_fixture.json` |
| `cue-divergence-model` | Stage-gated developmental-cue and tissue-use divergence counterexample; requires paired time-resolved cue and independent lineage maturation readouts alongside T24/T25 | `examples/cue_divergence_fixture.json` |
| `mechanical-cue-model` | Four-world anisotropic mechanical boundary-cueing and axis-polarity counterexample; requires paired signed biaxial wall strain and independent signed axis-polarity readouts alongside T24/T25 | `examples/mechanical_cue_fixture.json` |
| `shunt-redistribution-model` | Three-world vascular shunt-redistribution and edema-masking counterexample (closes T18 Competing Failure #3); requires paired branch-resolved maturation and edema-fraction readouts alongside T24/T25 | `examples/shunt_redistribution_fixture.json` |
| `ovine-partial-support-model` | Run the T36 synthetic dimensional ovine partial-fetal-support oxygen/CO2/pressure-flow research twin; invented units and values only, with no calibration, clinical relevance, human prediction or setpoints | `examples/ovine_partial_support_fixture.json` |
| `ovine-support-extensions-model` | Run the T37 additive synthetic dimensional ovine extensions fixture (event-split R_u(t) clamping, synthetic CO2 buffer, cerebral/visceral split, fetal shunt); invented units and values only, with no calibration, clinical relevance, human prediction or setpoints | `examples/ovine_support_extensions_fixture.json` |
| `ovine-observability-model` | Run the T38 additive synthetic dimensional ovine 4-world observability counterexample (isoresistance swap + dyadic shunt-vs-fouling exact binary64 witnesses, unpriced dimensional channel catalog); invented units and values only, with no calibration, clinical relevance, human prediction or setpoints | `examples/ovine_observability_fixture.json` |
| `ovine-handoff-compatibility-model` | Run the T39 additive synthetic dimensional ovine 4-world support-change handoff compatibility counterexample (staged vs abrupt vs late vs overshoot, settled post-handoff binary64 identity, unpriced handoff channel catalog); invented units and values only, with no calibration, clinical relevance, human prediction or setpoints | `examples/ovine_handoff_compatibility_fixture.json` |
| `measurement-ledger` | Pure verification and consolidation rollup over strictly verified T25 and T32–T35 bundles (12 required + 13 excluded/insufficient channels, all prices null, zero new physics) | verified T25 (`--platform`) and T32–T35 (`--t32`..`--t35`) bundles |
| `dimensional-measurement-ledger` | Pure verification and phase-scoped consolidation rollup over strictly verified T36–T39 synthetic dimensional ovine bundles (normalizes T38/T39 unpriced channels, preserves `arterial_pressure_mmHg` transient-required vs steady-state/post-settle bulk-confounded scoping, all prices null, zero new physics) | verified T36–T39 (`--t36`..`--t39`) bundles |
| `habitat-interface` | Map a synthetic site-comparison-style JSON into a dimensionless station-support bookkeeping summary; no habitat code, real coupling or life-support validation | `examples/habitat_interface_fixture.json` |
| `habitat-stress-matrix` | Audit per-channel synthetic habitat support stress, coincident ledger crossings and 1x/4x dimensionless station contention bookkeeping without readiness/safety scoring | `examples/habitat_multichannel_stress_fixture.json` |
| `habitat-duty-sweep` | Sweep an internal dimensionless duty-fraction and contention-multiplier grid over the same synthetic habitat interface; no measured duty cycle, capacity model or safety scoring | `examples/habitat_interface_fixture.json` |
| `habitat-occupancy-rollup` | Roll up declared autonomy/occupancy ledger entries with explicit undeclared markers (never imputed); no schedule, capacity or readiness model | `examples/habitat_occupancy_fixture.json` |
| `settlement-contribution` | Run the synthetic settlement-001 perfusion-interface & missing-channel rollup bridge and emit `settlement-contribution/1` (all dimensional resources `not_assessed`, no readiness/clinical scores) | `examples/settlement-001/scenario.json`, `examples/habitat_occupancy_fixture.json`, `examples/habitat_farm_water_fixture.json` |
| `settlement-multisite` | Build the dimensionless 7-site settlement-002 gravity/power/atmosphere sensitivity matrix and emit `settlement-contribution/2` (all 9 resources `not_assessed` across 7 sites, zero cross-site summation, no readiness/clinical scores) | `examples/settlement-002/scenario.json`, `examples/habitat_occupancy_fixture.json`, `examples/habitat_farm_water_fixture.json` |
| `emit-settlement-003` | Emit the synthetic `settlement-003` `operations-contribution/1` JSON (`neonatal-support-research`, dimensionless in-silico tasks & longevity links only, `capabilities: []`, no clinical/device readiness) | `examples/settlement-003/scenario.json` |
| `emit-settlement-004` | Emit the synthetic `settlement-004` `operations-contribution/2` JSON (`neonatal-support-research`, 6 enclosed habitats + `deep-space-ship` dimensionless zero-g boundary-exchange tasks, `capabilities: []`, `evidence_depth: "in_silico_or_synthetic_only"` longevity links, no clinical/flight/device readiness) | `examples/settlement-004/scenario.json` |
| `emit-settlement-005` | Emit the synthetic `settlement-005` `operations-contribution/3` JSON (`neonatal-support-research`, 7-site dimensionless tasks + `orbital-station`/`deep-space-ship` multi-unit contention & sensor-failover observability task, active-only dependencies, `capabilities: []`, `evidence_depth: "in_silico_or_synthetic_only"` + `owner_review_status: "not_applicable_synthetic_or_curriculum"` longevity links, no clinical/IVF/flight/device readiness) | `examples/settlement-005/scenario.json` |
| `emit-settlement-006` | Emit the synthetic `settlement-006` 20-scenario dimensionless habitat bus-closure audit (`dimensionless-habitat-bus-closure-audit/1` via `habitat_interface`, `habitat_stress`, `multi_unit_contention`, `sensor_failover`) and `operations-contribution/4` JSON (`neonatal-support-research`, `capabilities: []`, `altered_intercellular_communication` `in_silico_or_synthetic_only` / `not_applicable_synthetic_or_curriculum` longevity links, zero biological/gestational/life-support readiness) | `examples/settlement-006/scenario.json`, `examples/settlement-006/habitat-bus-closure-input.json` |
| `emit-settlement-007` | Emit the synthetic `settlement-007` 28-scenario Moon/Mars transient bus-switching, `sensor_failover` hysteresis/multi-outage, and `multi_unit_contention` reserve-capacity audit (`dimensionless-transient-bus-failover-hysteresis-audit/1`, zero missing-channel imputation, dynamic `key_findings`) and `operations-contribution/5` JSON (`neonatal-support-research`, `capabilities: []`, `altered_intercellular_communication` `in_silico_or_synthetic_only` / `not_applicable_synthetic_or_curriculum` longevity links, zero biological/gestational/life-support readiness) | `examples/settlement-007/scenario.json`, `examples/settlement-007/transient-bus-input.json` |
| `acquisition-spec-model` | Compute the dimensionless minimum-measurement acquisition specification from the twin; no empirical fit | `examples/acquisition_spec_fixture.json` |
| `platform-requirements-model` | Turn the published acquisition specification into the dimensionless capability worksheet; prices stay unknown | `examples/platform_requirements_fixture.json` and an `acquisition-spec-model` bundle (`--spec`) |
| `spatial-delivery-model` | Run the dimensionless spatial internal-delivery identifiability fixture; no empirical fit | `examples/spatial_delivery_fixture.json` |
| `whole-path-twin` | Run the dimensionless whole-path system twin across interface variants; no empirical fit | `examples/whole_path_twin_fixture.json` |
| `visualize-twin` | Publish an offline interactive 3D trajectory viewer and static SVG (all **17** dimensionless trajectory bundle kinds as `dimensionless_twin_3d_visualization` [byte-identical] + **4** explicitly reviewed synthetic dimensional ovine kinds T36/T37/T38/T39 as unit-labeled `dimensional_twin_3d_visualization`) | a verified `simulate`, `transport-model`, `mechanics-model`, growth-scaling, spatial-delivery, growth-mechanics, whole-path, mechanical, reciprocal, sensor-failover, common-cause-fault, multi-unit-contention, transition-demand, station-observability, cue-divergence, mechanical-cue, shunt-redistribution, `ovine-partial-support-model`, `ovine-support-extensions-model`, `ovine-observability-model`, or `ovine-handoff-compatibility-model` twin bundle (`--bundle`) |
| `simulate` | Run a dimensionless, nonphysiologic exchange fixture | `examples/exchange_fixture.json` |
| `identifiability-report` | Analyze dimensionless input/conversion identifiability from a synthetic trajectory | `examples/exchange_fixture.json` and the `simulate` trajectory |
| `design-sweep` | Compare bounded seeded cadence/noise, monitor-fault and event-timing profiles | `examples/exchange_fixture.json` |
| `desk-status` | Read-only discovery of a local ResearchDesk ectogenesis blueprint | a ResearchDesk server on a numeric loopback address |
| `transport-model` | Run a dimensionless two-compartment transport theory fixture | `examples/transport_fixture.json` |
| `mechanics-model` | Run a dimensionless Kelvin–Voigt mechanics theory fixture | `examples/mechanics_fixture.json` |
| `verify-transport` | Measure dimensionless transport Euler error against a closed-form reference | `examples/transport_fixture.json` |
| `verify-mechanics` | Check dimensionless mechanics against a closed-form piecewise-load reference | `examples/mechanics_fixture.json` |
| `verify-transport-matrix` | Check transport Euler convergence across seven dimensionless rate regimes | `examples/transport_fixture.json` |
| `verify-bundle` | Verify a published bundle's receipt, files, parent ancestry and declared dependencies | any published bundle directory |
| `rerun-bundle` | Bounded offline exact-byte rerun and receipt-backed reproduction report (45 supported bundle kinds; all 39 legacy self-contained kinds including standalone `audit-mouse-length-splits`, `benchmark-fault-detectors`, `benchmark-alarm-persistence`, and T36–T39 dimensional ovine kinds, plus all 6 clean-checkout Decision D29 benchmarks: `placental-transport-benchmark/1`, `niche-relaxation-benchmark/1`, `avascular-diffusion-benchmark/1`, `carbon-partitioning-benchmark/1`, `ap-oxygenator-benchmark/1`, `causal-state-estimation-benchmark/1`; opt-in external D29 bundles are rejected pre-plan) | `synthetic_exchange_software_fixture`, `synthetic_exchange_observability_diagnostic`, `synthetic_exchange_design_sweep`, theory/verification (`transport-model`, `mechanics-model`, `verify-transport`, `verify-mechanics`, `verify-transport-matrix`, `transport-identifiability`, `collection-accounting`), all 17 D12 tasks (`T19–T35`), `dimensionless_fault_detector_benchmark`, `dimensionless_alarm_persistence_benchmark`, `reviewed_evidence_map`, standalone `developmental_observation_intake` / `mouse_embryo_length_split_audit` / `specimen_phenotype_intake`, `machine_schematic`, `dimensionless_settlement_perfusion_bridge`, `dimensionless_habitat_occupancy_rollup`, `dimensional_ovine_partial_fetal_support`, `dimensional_ovine_support_extensions`, `dimensional_ovine_observability`, `dimensional_ovine_handoff_compatibility`, and clean-checkout `dimensional_placental_transport_benchmark`, `dimensional_niche_relaxation_benchmark`, `dimensional_avascular_diffusion_benchmark`, `dimensional_carbon_partitioning_benchmark`, `dimensional_ap_oxygenator_benchmark`, `dimensional_causal_state_estimation_benchmark` bundles (`--bundle`) |

### Source audits and intake notes

What follows is the detailed account of each source audit and intake module, roughly in the order the work was done. Each paragraph keeps its own limits; none of these candidates establishes continuous human gestation.

The [niche-source qualification](NICHE_SOURCE_QUALIFICATION.md) adds
`audit-guo-source`: a pinned read-only audit of mouse niche mechanical/profile
cells and developmental percentages. It separates candidate observation intake
from unqualified mechanical quantities, specimen pairing, equivalence and causal
claims. Source row counts remain separate from verified biological n.

The [feasibility strategy](FEASIBILITY_STRATEGY.md) now prioritizes a remodelable
maternal niche, the same-unit transition to sustained exchange, and joint
support/development outcomes. New early mouse niche evidence and ovine growth
findings refine the hybrid-interface hypothesis and its failure conditions;
they establish no continuous human path or operating specification.

The [early exchange transition](EARLY_EXCHANGE_TRANSITION.md) refines the
biological boundary to include yolk-sac and other extraembryonic functions.
It separates supportive niche effects, connected exchange, developmental
function relay and durable outcomes. A pinned primary-source inventory retains
species distinctions, adverse later findings and unresolved timing; none of
these candidates establishes continuous human gestation.

The [functional support routes](FUNCTIONAL_SUPPORT_ROUTES.md) compare the
growing biological interface with a bounded placental-bypass hypothesis.
A 2026 mouse preprint motivates that comparison; an inspected peer-reviewed
metabolic reference separates delivery from developmental use. Published
source workbooks retain sample/time distinctions and a normalization
label/formula discrepancy; biological fitting and human continuity remain
unestablished.

The [terminal-boundary intake](MIDGESTATION_BOUNDARY.md) adds a runnable candidate
card with nine qualitative preprint findings and one missing follow-up
requirement. It preserves late adverse effects, different starting cohorts,
unknown unit continuity and unpinned original source bytes. Intake reports now
retain an explicit `preprint` class independently of local review status.

The [material handoff requirements](MATERIAL_HANDOFF_REQUIREMENTS.md) distinguish
uptake into support tissue from onward passage, secretion and recipient use.
A pinned mouse source supplies a 14-record candidate intake with compartment,
material, quantity basis and assessment context. It preserves mixed findings,
selection and missing follow-up; the added metadata establishes no mechanism
or continuous gestation.

The [support/development comparison](SUPPORT_DEVELOPMENT_DISCORDANCE.md) adds
`audit-yolk-sac-source`: a pinned read-only audit of 310 source cells that retains
a manuscript/table timing discrepancy and excludes unqualified concentrations
from observation intake. Selected mouse component assays coexist with an
embryo-arrest narrative; same-unit function/progression and causal explanation
remain unqualified.

The [moving-boundary requirement](DYNAMIC_BOUNDARY_REQUIREMENTS.md) adds a pinned
mouse implantation source with eleven comparative findings and a missing linked
follow-up. It separates early composite morphology from membrane presence and
model-inferred forces, and qualifies public imaging metadata as a segmentation
resource. Prior yolk-sac supplements now clarify aggregate cohort counts and
batch replication without establishing individual pairing or human feasibility.

`audit-boundary-source` now audits that study's native Figure 6 CSV archive:
it recovers 53 candidate length/cell-count key pairs and retains 17 length-only
records. Boundary trajectories lack an embryo ID, so a shared dataset code
cannot establish a boundary/outcome join. Original units, nested labels, zeros
and the caption/track-label discrepancy remain explicit; no biological fit is
performed.

The [boundary reanalysis contract](BOUNDARY_REANALYSIS_CONTRACT.md) separates
paired morphology, earlier coordination and conditional shape prediction.
Inspected appendix evidence retains successful-development selection, a later
model mismatch in one of three validation embryos, the held-out measured growth
input and an unqualified absolute force scale. Public segmentation code metadata
and selected files do not recover the missing embryo/outcome map.

The [maternal-interface requirements](MATERNAL_INTERFACE_REQUIREMENTS.md) add
a living mouse uterine-tissue comparator and a 12-record candidate intake.
They separate favorable early attachment from retained embryos, assessed
embryonic compartments and maternal-state readouts. Native source tables explain
assay withdrawals and preserve a conditional count discrepancy; no same-unit
exchange path, biological fit or human gestation claim is established.

The [interface source qualification](SOURCE_QUALIFICATION.md) audits the Hori
2024 Figure 5G workbook and two Bhide 2026 kinetic supplements. The new
`audit-hori-source` command extracts 48 source-located Papp endpoints into a
candidate intake and descriptive summaries. These are published coefficients
with their exact reported units, separate from model fixtures. The inspected
files cannot support an independent-unit transport benchmark; missing
trajectories, unit linkage and review requirements are recorded explicitly.

[Interface feasibility](INTERFACE_FEASIBILITY.md) now defines separate
exchange-identifiability and tissue-interaction questions. The runnable
`transport-identifiability` diagnostic exposes an exact core-only ambiguity
and an equilibrium rate-scale ambiguity in the dimensionless equations.
It specifies why paired transient observations matter without assigning
biological parameters. An early implantation source and its public data/code
resources remain candidates awaiting phenotype linkage and human review.

The [early-interface reanalysis contract](CREST_REANALYSIS_CONTRACT.md)
recovers source-declared pools and overlapping membership, with an offline
`audit-crest-linkage` command. Observation intake now retains pool members
and rejects overlapping independence assertions. Pool labels cannot establish
individual developmental continuity; actual functional values and specimen
links remain a separate data requirement.

The [phenotype intake](PHENOTYPE_INTAKE.md) validates starting specimen
rosters, endpoint coverage, exclusions and experiment/source hierarchy.
`validate-phenotypes` preserves exact source units and produces descriptive
groups without estimating an effect. Its example is entirely artificial
and dimensionless; the original functional measurements remain outstanding.

The [selective-interface exploration](SELECTIVE_INTERFACE_FEASIBILITY.md)
checks two additional primary human tissue-model studies and distinguishes
nutrient delivery, barrier leakage, injury and endocrine readouts.
`audit-fattahi-source` preserves published functional values and source
locators without inferring specimen pairing or fitting a physiological model.

The [collection-accounting exploration](COLLECTION_ACCOUNTING.md) recovers
embedded native Prism CSV tables from a pinned placental-perfusion supplement
with `audit-roelofsen-source`. Processed percentages, source-declared replicate
counts and unresolved donor linkage stay explicit. `collection-accounting`
constructs dimensionless counterexamples separating concentration, inventory,
collection and unresolved sinks; it assigns no biological parameters.

The [native-data qualification card](ROELOFSEN_DATA_REQUIREMENTS.md) now resolves
the referenced trajectory time unit and adds a cell-level candidate intake.
Selection of successful perfusions, starting/excluded attempts, specimen links
and tissue subcolumns remain explicit review requirements. Observation intake
can verify local source bytes while preserving those unresolved identities.

The [Mathiesen perfusion qualification](MATHIESEN_PERFUSION_QUALIFICATION_2026-10-10.md)
adds a pinned source-cell intake of maternal/fetal placental reservoir
concentrations, source-run windows and missingness counts for five analytes.
It retains the separate, unreconciled selection funnel and 22-run workbook.
The descriptive tryptophan ratio is not flux; missing sample-volume/removal,
inventory/recovery and calibration records keep dimensional permeability (`PS`)
and mass-balance fitting ineligible. Under Decision D29, the opt-in
`placental-transport-benchmark --mathiesen <cell_observations.csv>` extension
evaluates concentration-space `[1/min]` nested `M0/M1/M2` kinetics and
`11β-HSD2` carbenoxolone perturbation without inferring unmeasured volumes or
dimensional `PS`. Run `audit-mathiesen-source` (including `--s3-table` for a
non-joining candidate key screen) followed by `validate-observations` to
reproduce the candidate bundles.

- [OLLIVIER_2026_ACICLOVIR_PERFUSION_SOURCE_SCREEN_2026-11-12.md](OLLIVIER_2026_ACICLOVIR_PERFUSION_SOURCE_SCREEN_2026-11-12.md) reconciles all 44 aciclovir/antipyrine Table S1 source cells, qualifies the Results-versus-Table S1 metric swap, and retains the implied Vf/Vm volume-ratio identifiability diagnostic; no dimensional fit or biological capability is inferred.

### Example commands and outputs

Windows PowerShell forms of the main fixture commands, each writing a new directory under `artifacts/`.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\wombmodels evidence-report --ledger config/evidence.json --out artifacts/evidence-v1
.venv\Scripts\wombmodels simulate --config examples/exchange_fixture.json --out artifacts/exchange-v1
.venv\Scripts\wombmodels identifiability-report --config examples/exchange_fixture.json --trajectory artifacts/exchange-v1/trajectory.csv --out artifacts/identifiability-v1
.venv\Scripts\wombmodels rerun-bundle --bundle artifacts/exchange-v1 --out artifacts/exchange-reproduction-v1
.venv\Scripts\wombmodels rerun-bundle --bundle artifacts/identifiability-v1 --out artifacts/identifiability-reproduction-v1
.venv\Scripts\wombmodels design-sweep --config examples/exchange_fixture.json --out artifacts/design-sweep-v1 --replicates 8
.venv\Scripts\wombmodels transport-model --config examples/transport_fixture.json --out artifacts/transport-v1
.venv\Scripts\wombmodels transport-identifiability --config examples/transport_identifiability_fixture.json --out artifacts/transport-ambiguity-v1
.venv\Scripts\wombmodels mechanics-model --config examples/mechanics_fixture.json --out artifacts/mechanics-v1
.venv\Scripts\wombmodels validate-observations --dataset examples/observation_intake_fixture.json --out artifacts/observation-intake-v1
.venv\Scripts\wombmodels verify-transport --config examples/transport_fixture.json --out artifacts/transport-verification-v1
.venv\Scripts\wombmodels verify-transport-matrix --config examples/transport_fixture.json --out artifacts/transport-matrix-v1
.venv\Scripts\wombmodels verify-mechanics --config examples/mechanics_fixture.json --out artifacts/mechanics-verification-v1
.venv\Scripts\wombmodels whole-path-twin --config examples/whole_path_twin_fixture.json --out artifacts/whole-path-v1
.venv\Scripts\wombmodels visualize-twin --bundle artifacts/whole-path-v1 --out artifacts/whole-path-3d-v1
.venv\Scripts\wombmodels verify-bundle --bundle artifacts/whole-path-3d-v1 --strict
.venv\Scripts\wombmodels verify-bundle --bundle artifacts/identifiability-v1 --strict
.venv\Scripts\wombmodels habitat-interface examples/habitat_interface_fixture.json --out artifacts/habitat-interface-v1
.venv\Scripts\wombmodels habitat-stress-matrix examples/habitat_multichannel_stress_fixture.json --out artifacts/habitat-stress-v1
.venv\Scripts\wombmodels habitat-duty-sweep examples/habitat_interface_fixture.json --out artifacts/habitat-duty-sweep-v1
.venv\Scripts\wombmodels habitat-occupancy-rollup examples/habitat_occupancy_fixture.json --out artifacts/habitat-occupancy-v1
.venv\Scripts\wombmodels placental-transport-benchmark --root . --out artifacts/placental-transport-v1
.venv\Scripts\wombmodels niche-relaxation-benchmark --out artifacts/niche-relaxation-v1
.venv\Scripts\wombmodels desk-status --url http://127.0.0.1:8092
```

Each output destination must be new. Evidence reports include claims, a species-separated stage map, a transition map with source links where reported, requirements, the offline zero-network Species × Stage Coverage & Failure-Wall Atlas (`gestation_atlas.svg`, `gestation_atlas.html`, `sources.csv`), the original input and a receipt. The transition CSV retains source locators, claim/source IDs and unit IDs when available; unsupported human edges remain `not_reported`, and no path-readiness score is computed. Simulations include trajectories, balance residuals, synthetic sensor fault metrics, the original fixture configuration and a receipt. The identifiability report retains an explicitly labeled integral-balance residual diagnostic and adds a noise-aware, nonnegative state fit plus a forward forecast trained through 70% of dimensionless run duration. It verifies the simulation receipt and event schedule, then scores later readings without using them as predictors. Its approximate prediction interval and all fitted values remain synthetic software diagnostics, not independent validation. Artifact formats are CSV, JSON, SVG/HTML and Markdown.

`design-sweep` compares three requested output-cadence factors with three sensor-noise multipliers using bounded seeded replicates (1–20 per design, within a four-million scheduled-sample budget). When monitor faults are configured, it also contrasts those intervals with a profile that removes injected monitor faults but retains wall outages and power-linked missing readings. Configurations with outages or monitor faults include a reflected event-timing profile that preserves interval lengths while moving events across the fixture timeline. `sweep_plan.json` records actual cadence/noise settings and the interval schedule for each timing profile. Each run reports a forward state-model forecast trained through 70% of dimensionless duration, a last-training-reading baseline, prediction-interval coverage and synthetic rate-recovery errors. The older same-run and leave-one-seed-out balance residuals remain as clearly labeled consistency checks: their interval predictors contain the observations being scored. All forecasts and replicates share one synthetic fixture and schedule; they are software diagnostics, not independent experimental validation or biological sampling recommendations.

The fixture has invented **dimensionless** stocks, rates, times and thresholds. It represents substrate conversion into waste, powered input and clearance, wall-power interruptions, finite backup reserve, and synthetic sensor bias/dropout. There is no conversion from its time coordinate into hours, gestational weeks or nine months. It computes no fetal physiology, development, probability of birth, machine-control action or biological safety rating.

Two additional theoretical fixtures make alternative equations and future measurable outputs explicit: a two-compartment transport model compared with a well-mixed reference, and a Kelvin–Voigt viscoelastic response compared with an instantaneous elastic reference. Each artifact names one developmental research track while keeping all model values dimensionless. [THEORETICAL_MODELS.md](THEORETICAL_MODELS.md) documents their equations, assumptions, identifiable measurements, alternatives and the shared [developmental observation contract](schemas/developmental-observation.schema.json). These fixtures are not biologically calibrated and do not set organismal or device parameters.

`validate-observations --dataset PATH --out NEW_DIRECTORY` checks a bounded, source-linked dataset card against [observation-dataset.schema.json](schemas/observation-dataset.schema.json). It retains species, actual interval, exact reported units, unit hierarchy, comparators, uncertainty, missingness, declared source-hash metadata and explicit transition-continuity states. Its report partitions records into exact matching groups without converting units or pooling values. Optional `cohort_coverage` records in [cohort-coverage.schema.json](schemas/cohort-coverage.schema.json) retain source-level counted entities, population frames, endpoint denominators, raw disposition labels/counts, each assertion's membership within or outside its denominator, printed percentages and source-located assay-selection statements separately from individual observation records. The report emits `cohort_coverage.csv`, `cohort_dispositions.csv` and `cohort_coverage_checks.csv`; count closure is calculated only when the source explicitly establishes a common cohort/window, complete dispositions, and mutually exclusive and exhaustive categories. Otherwise the check remains unassessed. Matching labels never create specimen identities or developmental continuity. The Hiraoka candidate preserves the reported 24h percentage alongside its differing count ratio and records later-assay withdrawals outside the later denominator without deriving a missing withdrawal count. To check source bytes available locally, add `--source-root DATA_DIRECTORY` and set an artifact's optional `local_path` to a relative file beneath that directory. The command streams files read-only, rejects symlinks and paths that escape the root, and caps total hashing at 2 GB. Source URIs are never fetched; source files are never copied into the bundle. Its receipt records the submitted dataset JSON and generated outputs, while the file-level report records hashes observed at verification time. A locally recorded source review is not authenticated, identifier counts are not verified biological units, and matching bytes do not establish rights, transcription accuracy, or data eligibility. The command performs no assay and runs on the Python standard library only.

Observation cards may optionally declare `assay.functional_evidence_class` as `direct_function_measurement`, `biological_response_proxy`, `developmental_outcome` or `other`. This records how an endpoint relates to a functional claim: a biomarker concentration can be a response proxy, while a directly observed transport quantity can be a process measurement. A developmental outcome can include growth, survival, an adverse effect, transition, or follow-up. Neither class proves sufficiency, mechanism or health. Missing classes remain unclassified; endpoint names are never used to infer them. The intake report counts declared classes and the observation/group CSV exports preserve them.

Observation records may also include source-located `measurement_conditions` such as operating mode and flow. These are validated and exported with each observation, and exact comparison groups include them so results from different settings remain separate. Conditions preserve test context; they do not imply repeat measurements, independent samples or pairs.

Observation artifacts can optionally declare `developmental_scope`: species, a list of stage tracks, exact `time_unit`, numeric or null `start`/`end`, and a `source_locator`. A null source bound preserves an unknown endpoint without discarding the known one. Records bind to the artifact named by `stage_source_artifact_id`; species, stage and exact time units must match. Every numeric record bound must satisfy all known source bounds, even when the other record bound is missing. Textual record intervals remain unassessed. Only fully numeric source and record intervals can be contained; partial checks remain included in `n_not_assessed` and are separately counted as `n_partially_checked`. Missing bounds are never inferred from prose. The receipt-bound `source_scopes.csv` and `source_interval_checks.csv` retain locators and each record's check status. This checks curated metadata, not the source transcription or biological continuity. Existing dataset cards can omit the scope, with an explicit unassessed status. The runnable [intake example](examples/observation_intake_fixture.json) uses invented dimensionless metadata and placeholder URLs; it supplies no biological evidence.

The curated evidence ledger also supports optional structured `interval_components` on sources and claims. When a cited source provides them, each claim must use the same axis and exact unit and remain within the source's numeric bounds; the validator does not convert units or infer ranges from prose. These bounds are curated metadata, not automated source transcription or scientific-review verification.

`verify-transport` evaluates the transport fixture's forward-Euler trajectory at five requested step sizes against an independent closed-form solution of the same constant-coefficient two-state equations. It publishes a receipt-bound convergence curve and the finest-step pointwise errors. The command is a numerical accuracy check for one supplied fixture configuration, not external validation or evidence about an organism.

`verify-transport-matrix` repeats that accuracy check across seven deterministic dimensionless regimes: the supplied configuration, zero dynamics, exchange-only, transfer-only, unequal coupled rates, high mixing and near-degenerate weak coupling. It publishes each exact scenario configuration, five-level error curves and a finest-step pointwise file per regime. Derived profiles reduce their step to a stated explicit-stability bound; an unstable supplied baseline is rejected. The fixed profiles are software stress cases, not biological parameters or experimental conditions.

`verify-mechanics` checks every mechanics output time against a separate piecewise-load convolution solution, with explicit pointwise and load-boundary error files. It covers exponential relaxation for positive elasticity and linear creep at the zero-elasticity limit. Since the production mechanics solver already uses an exact transition on every constant-load interval, this report is a closed-form consistency check rather than a step-halving convergence study or external validation.

## Verify a bundle after moving it

Every bundle now carries `reproduction_plan.json` beside its receipt: the
package version, Python version, declared dependencies, the command template, the
inputs, the complete expected file set and the interpretation limits. It contains
no absolute paths, so a copied bundle stays self-describing.

`wombmodels verify-bundle --bundle DIRECTORY` checks that bundle on its own.
It validates the receipt's structure without a schema library, rejects symlinked
and oversize outputs before reading them, recomputes every SHA-256 and byte
count, and resolves the recorded parent receipt. `identifiability-report` bundles
now copy the exact source `simulate` receipt in as `source_receipt.json`, so
ancestry still resolves after the original simulation directory is deleted.
Resolution requires the archived parent bytes to match both the metadata digest
and the hash and byte count in the output inventory.
The verifier reads the command and dependencies from the same plan bytes it
checks against the receipt. Both fields are null if the plan is missing,
undeclared, altered or invalid.

`wombmodels verify-bundle --bundle DIRECTORY --receipt-out NEW_FILE` also
publishes a deterministic verification receipt while preserving the usual JSON
report on stdout. Receipt files are staged beside their destination and
published with an atomic, exclusive hard link. Existing destinations,
destinations inside the bundle, and symlinked destinations or parents are
refused. The command exits **0** for verified bytes, **1** after publishing an
integrity-failure receipt, and **2** for malformed input or destination errors.
The module-level `python -m wombmodels.bundle_verification --directory DIRECTORY
--json-out NEW_FILE` interface uses the same serialization and publication
helpers.

The report keeps the questions apart: `bytes_verified` (bundle integrity),
`ancestry_resolved` (the declared parent receipt travels with the bundle and
matches), `scientific_review`, always `not_established_by_this_tool`, and
`reproduction`, always `not_attempted`. A verification receipt covers file
integrity, ancestry and the verification environment only: it is not a model
rerun and establishes no numerical, physiological, biological or clinical
validation. `--strict` also fails on undeclared top-level entries and on
bundle kinds this package does not publish.
The GitHub Actions workflow runs `verify-bundle --strict` on its simulation and
identifiability bundles, then reruns fresh and renamed copies after the original
bundles are deleted. It strictly verifies every reproduction report and compares
fresh and relocated report/receipt bytes. The matrix's regression suite also
covers relocated simulation replay and actual CLI rejection of a one-byte
mutation for each supported kind.

### Bounded offline reruns

`wombmodels rerun-bundle --bundle DIRECTORY --out NEW_DIRECTORY` originally introduced M5 exact-byte reruns for
`synthetic_exchange_software_fixture` and
`synthetic_exchange_observability_diagnostic` and now spans **45** self-contained trusted package bundle kinds (adding `design-sweep`, all 7 theory/verification kinds, all 17 D12 tasks `T19–T35`, `benchmark-fault-detectors`, `benchmark-alarm-persistence`, `evidence-report`, standalone `validate-observations` / `audit-mouse-length-splits` / `validate-phenotypes`, `schematics`, `settlement-contribution`, `habitat-occupancy-rollup`, the T36/T37/T38/T39 dimensional ovine kinds `ovine-partial-support-model`, `ovine-support-extensions-model`, `ovine-observability-model`, and `ovine-handoff-compatibility-model`, plus all 6 clean-checkout Decision D29 benchmarks `placental-transport-benchmark/1`, `niche-relaxation-benchmark/1`, `avascular-diffusion-benchmark/1`, `carbon-partitioning-benchmark/1`, `ap-oxygenator-benchmark/1`, and `causal-state-estimation-benchmark/1` — with opt-in external D29 bundles rejected pre-plan). Their reproduction plans declare
an entry point, exact inputs and staging map, fixed trusted-runner template, and
the `synthetic_bundle_reproduction_check` report kind. The harness strictly
verifies the source and required ancestry, checks the complete plan and all
current implementation hashes plus package version, and only then stages exact
allowlisted bytes. It never evaluates a plan command, executes bundle-selected
code, or uses a shell.

Execution uses `python -I -B`, a scrubbed environment, temporary working
directory, 120-second timeout, and at most 64 KiB of retained stdout and stderr
per stream. Only stream hashes and capture counts are reported, not process
text. This is a bounded offline deterministic mechanism for fixed trusted package
entry points, **not** a general untrusted-code sandbox.

The report compares the complete expected and actual inventories, including the
receipt, and distinguishes missing, extra, and changed files with bounded
mismatch details. A separate payload-only summary is diagnostic and cannot
override a byte mismatch or introduce numeric tolerance. Reports are
receipt-backed, deterministic for identical inputs and implementation, contain
no timestamps or absolute paths, and publish `receipt.json` last. Strictly check
one with `wombmodels verify-bundle --bundle REPRODUCTION_DIRECTORY --strict`;
verification itself never reruns it.

Exit status is **0** only for `reproduced_exact`, **1** for `not_reproduced` or
`could_not_run` (including implementation mismatch, timeout, or nonzero child
exit), and **2** for malformed/source-verification/unsupported/destination
errors. Every output destination must be new. Source and archived-parent metadata
containers and output entries are explicitly type-checked, and plan versions
must match receipt-bound safe version metadata. Fresh and relocated acceptance
on 2026-11-16 used Python 3.12.16 for both supported kinds, including repeated
byte-identical reports and 28 real 0/1/2 CLI cases; evidence and command logs are
under `artifacts/m5-rerun-acceptance-2026-11-16-review/`. Same-interpreter
acceptance on 2026-11-27 used Python 3.10.22 and 3.13.18, with each interpreter
freshly generating both source bundle kinds. Fresh and relocated replays returned
0 and `reproduced_exact`; ancestry remained `no_parent_declared` for simulation
and `resolved` for identifiability; complete fresh/relocated report directories
matched byte-for-byte. A one-byte addition to each relocated source copy made
strict verification return 1 and rerun preflight return 2 without publication.
Command and receipt-hash records are under
`artifacts/m5-interpreter-compatibility-2026-11-27/`. Exact reproduction is a
software-determinism result only. The GitHub Actions matrix was not run locally.

## Developmental scope

| Research stage | First-release treatment |
| --- | --- |
| Preimplantation development | Explicit gap in this bounded source ledger |
| Implantation and placental interface formation | Unresolved stage and interface requirement |
| Postimplantation embryonic development | Mouse interval retained in mouse developmental notation |
| Partial support of an already-developed fetus | Ovine reports and intended human clinical scope kept separate |
| Transition into neonatal life | Separate from duration on support |
| Developmental and longer-term outcomes | Separate from physiological stability and survival |
| Continuous human IVF-to-birth gestation | Undemonstrated ambition in this ledger |

Different studies and species cannot be concatenated to claim a continuous gestation pathway. [EVIDENCE.md](EVIDENCE.md) describes source classes and the important adverse-growth finding; [METHODS.md](METHODS.md) gives the equations, boundaries and reproducibility contract.

```mermaid
flowchart LR
    A[Complete ectogenesis research ambition] --> B[Developmental stages and unresolved transitions]
    A --> C[Placental exchange and interface questions]
    A --> D[Endocrine, immune and developmental unknowns]
    A --> E[Monitoring and long-term outcome evidence]
    A --> F[Resources and power continuity questions]
    F --> G[Dimensionless software fixture]
    E --> H[Evidence ledger]
    B --> H
    C --> H
    D --> H
```

This diagram organizes research questions; its arrows do not describe a demonstrated biological system or an assembly plan.

## ResearchDesk bridge

RegenWorkbench's `ectogenesis` blueprint provides normal source searches, evidence campaigns and dossier exports. This repository remains independently installable. `desk-status` makes one read-only request to the usual local `/api/state` endpoint and prints only the ectogenesis title, starter IDs and evidence-axis IDs. It accepts a numeric loopback HTTP(S) origin, disables proxies, refuses redirects, caps response size, and submits no jobs. Other notes and campaigns are neither printed nor written to disk.

A local ResearchDesk server can be inspected with the command above. Without that server, the offline artifact commands still work. The bridge is research organization and source discovery; it has no live control API. Synthetic exchange outputs are not registered as biological assays or `experiment.json` records.

When the sibling repos share the documented workspace layout, RegenWorkbench's `compose.research.yaml` mounts this repo's `artifacts/` directory read-only. Its ectogenesis **Model bench** checks receipt/source bindings, output byte counts and SHA-256 values, and displays evidence, simulation, identifiability, cadence/noise/fault/event-timing sweep, dimensionless transport, and dimensionless mechanics reports; simulation cards can plot the sampled trace and modeled power states. Runtime fingerprints, prediction baselines, and limitations recorded in each report are visible beside their summaries. A matching receipt establishes file integrity only; it does not review the claims or validate the model. Generate a new bundle under `artifacts/` and refresh the view to discover it.

## Development and verification

From the parent shared workspace:

```powershell
docker compose run --rm dev bash -lc 'cd /workspace/artificial-womb-models && PYTHONPATH=src python3 -W error::ResourceWarning -m unittest discover -s tests -v'
```

On a host with Python, after installing the package:

```powershell
python -W error::ResourceWarning -m unittest discover -s tests -v
```

`artifacts/` is gitignored. It holds the published source files that the source audits pin by SHA-256 (not redistributed here) and the bundles built from them, so a fresh clone lacks it. Tests that audit those files carry `requires_local_evidence` ([tests/local_evidence.py](tests/local_evidence.py)) and are reported as **skipped**, never as passed. With the full local `artifacts/` tree nothing is skipped, and a missing or changed file inside a directory that is present still fails. Everything else runs in a clean clone, which is what GitHub Actions executes on Python 3.10, 3.12 and 3.13.

Before pushing, run `python3 -B -W error::ResourceWarning scripts/fast_tests.py` for the fast unit, physics, benchmark, engineering, and governance-contract inner loop (auto-discovering `tests/physics/`, `tests/benchmarks/`, and `tests/engineering/`), followed by `python3 -B scripts/clean_checkout_tests.py`. The clean-checkout runner exports the working tree as a clean clone would receive it (tracked and new files, `.gitattributes` applied, no `artifacts/`) into a temporary directory and runs the complete suite there, so a test that only passes beside the local evidence is caught. `.gitattributes` keeps the curated data under `config/observations`, `config/perfusion_observations` and `config/source_inventories` byte-exact, because tests, source inventories and the program register pin those files by SHA-256 and byte size.

The sensitivity and identifiability diagnostic asks whether scheduled measurements from this dimensionless fixture separate powered input from conversion. High parameter correlation, a poorly conditioned design, or weak later-interval fit expose ambiguity. These are diagnostics of software equations, not biological measurement design. [METHODS.md](METHODS.md) describes estimation and limits; [ROADMAP.md](ROADMAP.md) describes the research path.

## Credits, sources and licence

- **Research.** This repository maps, audits, and retrospectively benchmarks other people's published work; it does not reproduce experiments. The curated 54-source ledger ([EVIDENCE.md](EVIDENCE.md), `config/evidence.json`, owner-reviewed on `2026-12-08` with independent external review pending) cites peer-reviewed studies across mouse, sheep, pig, non-human primate, and human models — including [Partridge et al. 2017](https://doi.org/10.1038/ncomms15112), [Aguilera-Castrejon et al. 2021](https://doi.org/10.1038/s41586-021-03416-3), [Usuda et al. 2023](https://doi.org/10.3389/fphys.2023.1219185), and 51 additional sources tracked with DOIs/URLs in `config/evidence.json` — while keeping regulatory presentations (FDA 2023), institutional announcements (Hospital Clinic BCNatal 2026), unreviewed preprints (including Lokshtanov et al. 2026 bioRxiv), press reports, and repository records strictly separate from peer-reviewed measured results. The Decision D29 retrospective empirical benchmarks additionally credit all benchmarked primary studies and their data depositors: Faure Bardon et al. (2020), Mandelbrot et al. (2019), Eliesen et al. (2024), Ashley et al. (2022), Mathiesen et al. (2020), Guo et al. (2026), Aguilera-Castrejon et al. (2021), Bondarenko et al. (2023, PMC10476174), Lokshtanov et al. (2026 bioRxiv, explicitly separated as an unreviewed preprint), O'Rahilly & Müller (2010, doi:10.1159/000289817), Jauniaux et al. (2000, PMID 11106583 / PMC1885754), and Solmonson et al. (2022, Nature 604:349–353, CC BY 4.0), plus Wave D Module 3A & 3B engineering anchors and time-series comparators: Schubert et al. (2026, Pediatr Res, PMC13672049), Omecinski et al. (2023), Assali et al. (1960), Bonds et al. (1986), Weiner et al. (1992, explicitly excluded qualitative-only), Hoyos Banchon et al. (2025, PMC12583208), Blauvelt, Roy et al. (2025, PMC12478335), Heyer et al. (2025 PMC12417390 & 2026 PMC13593832), Naseh et al. (2026, PMC13221281), Giersiepen et al. (1990), Heuser & Opitz (1980), Zhang et al. (2011), and Villanueva-Baxarias et al. (2025, PLOS Comput Biol, PMC12124859 Dataset_S2). The dated source screens in the [document map](DOCUMENT_MAP.md) cover further studies and public datasets. Each audit or intake card records the source it inspected, its retrieval date and a SHA-256 for the file; the authors and data depositors retain all rights.
- **Software.** Python standard library only at runtime. GitHub Actions runs the tests, and GitHub renders the Mermaid diagram.
- **AI assistance.** Substantial assistance from AI coding tools, Anthropic's Claude among them (some commit trailers name it), went into the code, tests and documents. Analyses here were run by AI agents working from the owner's instructions; unless a document records a review by the owner or an independent reviewer, treat its results as unreviewed.
- **Licence.** The code is MIT licensed. Source papers retain their original rights; the ledger contains short attributed summaries and links, not redistributed article text or figures.
