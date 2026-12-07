# Settlement-006 6-habitat bus-closure audit & operations contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All weekly task hours, electrical bus-closure support-interface metrics, shared-station
> contention multipliers, multi-unit contention sweeps, sensor-failover sweeps,
> dependencies, and longevity links are synthetic and illustrative. Strictly dimensionless
> in-silico mathematical modeling and offline evidence-bookkeeping only; runtime is never
> equated with gestational time. Zero biological, gestational, clinical, neonatal, IVF,
> medical-device, therapeutic, wet-lab protocol, flight, habitation, or life-support
> readiness is claimed. `BG-001..015` remain **UNRESOLVED**, `sustainability` remains
> **`not_assessed`**, `physical_flight_ready` remains **`false`**, and
> `habitability_assessed` remains **`false`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-006` 9-site, 14-active-repository (10-zone) operations, physical closure, and
owner-S3 adjudication wave as zone `neonatal-support-research`. Six repositories pruned
between `settlement-004` and `settlement-005` remain recorded read-only in
`scenario.retired_repos` and are disallowed from live dependencies. The primary hub
allocation tie-break policy in `settlement-006` is `prefer_non_humanoid_stationary_first`
(with `standard` retained read-only for legacy comparison).

Three Phase-1 frozen artifacts are vendored byte-identically from the owner's
`habitat-resource-sandbox` hub:

- `examples/settlement-006/scenario.json` (`settlement-operations-scenario/4`, 16069 B, byte-exact)
- `src/wombmodels/settlement_006_contract.py` (vendored pure-stdlib validator/helpers, 96957 B, byte-exact)
- `examples/settlement-006/habitat-bus-closure-input.json` (copied byte-identically from `habitat-resource-sandbox/examples/settlement-006/habitat-bus-closure-womb-input.json`, `synthetic-habitat-support-interface-input/1`, 21522 B)

The emitter and checker live in `src/wombmodels/settlement_006.py` (Python standard library
only; no sibling repository is imported or discovered at runtime). Prior `settlement-001`
through `settlement-005` files and modules remain byte-identical and untouched.

## 20-scenario dimensionless habitat bus-closure audit

`src/wombmodels/settlement_006.py` runs four existing pure-stdlib dimensionless evaluators
in this repository against the vendored `examples/settlement-006/habitat-bus-closure-input.json`
and canonical dimensionless unit-level fixtures, emitting
[`examples/settlement-006/habitat-bus-closure-audit.json`](../examples/settlement-006/habitat-bus-closure-audit.json)
(`dimensionless-habitat-bus-closure-audit/1`):

1. `wombmodels.habitat_interface.habitat_interface` — maps declared dimensionless
   `support_interface` fields across all 20 scenarios (6 enclosed habitats × 3 regimes:
   `baseline_unmitigated`, `led_only_4p0`, `bus_closed`; plus uncrewed `satellite-platform`
   × 2 regimes: `baseline_unmitigated`, `bus_closed`).
2. `wombmodels.habitat_stress.habitat_stress_matrix` — audits per-channel active failures,
   coincident ledger crossings, and dimensionless `single_station_1x` vs `shared_station_4x`
   contention bookkeeping without emitting any readiness or safety score.
3. `wombmodels.multi_unit_contention._run_experiment` — evaluates shared-reservoir
   cross-unit fault propagation and boundary blindness on
   `examples/multi_unit_contention_fixture.json`.
4. `wombmodels.sensor_failover.sensor_failover` — evaluates independent-sensor disagreement
   and latching frozen-supplement fallback on `examples/sensor_failover_fixture.json`.

### Regime progression across the 20 scenarios (`dimensionless_bookkeeping_only`)

| Site | `baseline_unmitigated` service / state / 4x eff. / channels | `led_only_4p0` service (Δ) / state / 4x eff. | `bus_closed` service / state / 4x eff. / channels |
| --- | --- | --- | --- |
| `earth-subsurface` | `0.136556` / `shortfall` / `0.0` (sat.) / 4 ch (`thermal`) | `0.147662` (`+0.011106`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `moon-subsurface` | `0.117158` / `shortfall` / `0.0` (sat.) / 4 ch (`thermal`) | `0.126991` (`+0.009833`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `mars-subsurface` | `0.117179` / `shortfall` / `0.0` (sat.) / 4 ch (`thermal`) | `0.127016` (`+0.009837`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `earth-underwater` | `0.200273` / `shortfall` / `0.0` (sat.) / 5 ch (`atm`+`thermal`) | `0.213094` (`+0.012821`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `orbital-station` | `0.309587` / `shortfall` / `0.0` (sat.) / 4 ch (`thermal`) | `0.329007` (`+0.019420`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `sky-island` | `0.189438` / `shortfall` / `0.0` (sat.) / 5 ch (`atm`+`thermal`) | `0.202090` (`+0.012652`) / `shortfall` / `0.0` (sat.) | `1.0` / `nominal` / `1.0` / 0 ch |
| `satellite-platform` *(uncrewed; non-task comparison row)* | `0.810922` / `shortfall` / `0.243688` / 5 ch (`atm`+`thermal`) | *n/a (no CEA LED load)* | `1.0` / `nominal` / `1.0` / 0 ch |

### Key dimensionless findings and non-overclaiming limits

- **Unmitigated baseline (`7/7` shortfall):** Every unmitigated scenario triggers
  `partial_service`, `reserve_crossing`, `shortfall`, and `thermal_crossing` (plus
  `atmosphere_crossing` on `earth-underwater`, `sky-island`, and `satellite-platform`).
  All 6 enclosed habitats saturate completely (`effective_service_fraction = 0.0`) under
  `shared_station_4x` dimensionless contention bookkeeping.
- **LED-only `4.0 umol/J` mitigation (`6/6` shortfall):** Raising lighting efficacy alone
  improves `service_fraction` by only `+0.009833` to `+0.019420`; every enclosed habitat
  remains in `shortfall` with `thermal_crossing: true` and `shared_station_4x` saturation.
- **Bus-closed generation (`7/7` nominal in external bookkeeping):** Closing the upstream
  electrical bus clears all external `habitat_interface` and `habitat_stress` failure flags
  (`service_fraction = 1.0`, `shortfall_ratio = 0.0`, `0` active channels, `0` 4x saturations).
- **Internal contention & observability limits persist regardless of bus closure:**
  - `multi_unit_contention` confirms `qualification_status = "dimensionless_software_checks_passed"`
    with cross-unit fault propagation in `6/6` variant-fault cases (`living_interface`,
    `staged`, `synthetic` × `sensor_bias`, `actuator_offset`) and
    `contention_boundary_blind = true` (Unit B's boundary channels cannot distinguish
    shared-reservoir depletion caused by Unit A from a local delivery failure).
  - `sensor_failover` latches frozen-supplement fallback across `3/3` variants (`8/10`
    declared fault samples detected per variant, `0` false alarms, first detection at
    dimensionless `t = 4.5`) with `fault_isolation = "not_attempted"` and
    `internal_tissue_observed_by_fallback = false`.
- **Boundary:** `biological_measurements = false`, `physiologically_calibrated = false`,
  `human_gestation_prediction = false`, `life_support_validation = false`,
  `culture_chamber_specification = false`, `real_habitat_coupling = false`, and
  `readiness_or_safety_score_emitted = false`.

## Weekly operations tasks (`operations-contribution/4`)

| Task ID | Sites | Safety class | Required skills | Hours / week | Longevity hallmarks | `source_ref` |
| --- | --- | --- | --- | ---: | --- | --- |
| `artificial-womb-models:habitat-bus-closure-dimensionless-stress-audit` | 6 enclosed habitats | `S0_software_only` | `data_review_evidence` | `0.5` | `[]` | `src/wombmodels/settlement_006.py` |
| `artificial-womb-models:microgravity-contention-sensor-failover-observability` | `deep-space-ship`, `orbital-station` | `S0_software_only` | `data_review_evidence` | `1` | `[]` | `src/wombmodels/multi_unit_contention.py` |
| `artificial-womb-models:parameter-boundary-assumption-audit` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S3_crew_judgement_only` | `data_review_evidence` | `1` | `altered_intercellular_communication` | `THEORETICAL_MODELS.md` |
| `artificial-womb-models:perfusion-exchange-twin-sweeps` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S0_software_only` | `data_review_evidence` | `2` | `altered_intercellular_communication` | `src/wombmodels/whole_path_twin.py` |

- **`capabilities`:** explicitly `[]`.
- Uncrewed `satellite-platform` and terrestrial farm field site
  `earth-surface-rural-florida` carry no `neonatal-support-research` tasks.

## Longevity links and candidate-intake aging exclusion

Following López-Otín et al. (2023), *Cell* 186(2):243-278
(`doi:10.1016/j.cell.2022.11.001`), both longevity links remain strictly on
`altered_intercellular_communication` under `approach: "organ_replacement_or_perfusion"`
with `evidence_level: "in_silico_model"`,
`evidence_depth: "in_silico_or_synthetic_only"`, and
`owner_review_status: "not_applicable_synthetic_or_curriculum"`:

- `artificial-womb-models:dimensionless-perfusate-boundary-exchange` (`src/wombmodels/developmental_models.py`)
- `artificial-womb-models:dimensionless-spatial-delivery-observability` (`src/wombmodels/spatial_delivery.py`)

Both unreviewed developmental / acute-cannulation candidate observation files remain
explicitly excluded from aging-hallmark claims in `longevity_note`:

- `config/observations/eixarch_2026_ep09_20_il6_candidate.json` (excluded from `chronic_inflammation`)
- `config/observations/holm_2017_term_amino_acid_concentrations_candidate.json` (excluded from `deregulated_nutrient_sensing`)

## Live dependencies (active repositories only)

Retired `settlement-004` repositories remain read-only in `scenario.retired_repos` and are
absent from `dependencies`. Active live dependencies:

- `bioprinting-workbench` — comparative dimensionless Krogh/slab oxygen and nutrient transport equations.
- `habitat-resource-sandbox` — producer of `settlement-operations-scenario/4`, `settlement_006_contract.py`, `habitat-bus-closure-womb-input.json`, frozen 5/5 synthetic `deep-space-ship` ledgers, and crew capacity assumptions.
- `regen-workbench` — optional read-only ResearchDesk cataloging counterpart (`wombmodels desk-status`); synthetic outputs are never registered as biological assays.
- `uniStemCourseSimulators` — link-only cross-ledger reconciliation counterpart (`agriculture-construction-habitats` lesson 13).

## CLI reproduction and verification

```bash
# Re-emit to new paths (exclusive destinations)
PYTHONPATH=src python3 -B -m wombmodels.settlement_006 emit \
  --scenario examples/settlement-006/scenario.json \
  --bus-closure-input examples/settlement-006/habitat-bus-closure-input.json \
  --audit-out examples/settlement-006/habitat-bus-closure-audit.json \
  --out examples/settlement-006/operations-contribution.json \
  --repo-root .

# Verify all Phase-1 pins, deterministic audit & contribution bytes, and schema v4 compliance
PYTHONPATH=src python3 -B -m wombmodels.settlement_006 check

# Validate contribution directly with vendored contract validator
PYTHONPATH=src python3 -B -m wombmodels.settlement_006_contract validate-contribution \
  examples/settlement-006/operations-contribution.json \
  --scenario examples/settlement-006/scenario.json \
  --repo-root .

# Run full clean-checkout test suite with -W error::ResourceWarning
python3 scripts/clean_checkout_tests.py
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `src/wombmodels/settlement_006_contract.py` | 96957 | `334ecabac318a5b1de02e80c9c0de48862f680bea3ca8269428d02e5cadc6aca` |
| `examples/settlement-006/scenario.json` | 16069 | `ede4fbba0218b1fc2a05c4cf329e0730f952c81094161a45395d13ed16e92ff8` |
| `examples/settlement-006/habitat-bus-closure-input.json` | 21522 | `65369136972a829e452bd9c7ebedd6944e25ca7f573c1a20d3eff4e41eb4cd55` |
| `examples/settlement-006/habitat-bus-closure-audit.json` | 77157 | `975e983f30f470cd122213eee767eb0ca829d14932c84ba5a2b4789f3f249a07` |
| `examples/settlement-006/operations-contribution.json` | 13082 | `882ae7e61b6d5ae0b8baf891c2e6d7207d1ac2fff82ea39bb59a94306d0a8359` |

## Credits and upstream references

- `settlement-operations-scenario/4`, `operations-contribution/4`, and
  `habitat-bus-closure-womb-input.json` authored in the owner's synthetic
  `habitat-resource-sandbox` hub.
- Hallmarks of aging taxonomy cited in the scenario contract: López-Otín et al. (2023),
  *Hallmarks of aging: An expanding universe*, *Cell* 186(2):243-278,
  `doi:10.1016/j.cell.2022.11.001`.
- Pure Python standard library only; no sibling code is imported at runtime.
