# Settlement-007 transient bus switching, failover hysteresis audit & operations contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All weekly task hours, Moon/Mars transient bus-switching metrics, missing-channel
> telemetry-dropout markers, `sensor_failover` hysteresis sweeps, `multi_unit_contention`
> reserve-capacity sweeps, dependencies, and longevity links are synthetic and illustrative.
> Strictly dimensionless in-silico mathematical modeling and offline evidence-bookkeeping
> only; runtime is never equated with gestational time. Zero biological, gestational,
> clinical, neonatal, IVF, medical-device, therapeutic, wet-lab protocol, flight,
> habitation, or life-support readiness is claimed. `BG-001..015` remain **UNRESOLVED**,
> `sustainability` remains **`not_assessed`**, `physical_flight_ready` remains **`false`**,
> and `habitability_assessed` remains **`false`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-007` 9-site, 14-active-repository (10-zone) operations, transient bus-storage,
virtual-cell hook catalog, and owner-S3 adjudication wave as zone
`neonatal-support-research`. Six repositories pruned between `settlement-004` and
`settlement-005` remain recorded read-only in `scenario.retired_repos` and are disallowed
from live dependencies. The primary hub allocation tie-break policy in `settlement-007` is
`prefer_non_humanoid_stationary_first` (with `standard` retained read-only for legacy
comparison).

Three Phase-1A frozen artifacts are vendored byte-identically from the owner's
`habitat-resource-sandbox` hub:

- `examples/settlement-007/scenario.json` (`settlement-operations-scenario/5`, 16908 B, byte-exact)
- `src/wombmodels/settlement_007_contract.py` (vendored pure-stdlib validator/helpers, 107744 B, byte-exact)
- `examples/settlement-007/transient-bus-input.json` (copied byte-identically from `habitat-resource-sandbox/examples/settlement-007/transient-bus-womb-input.json`, `synthetic-habitat-support-interface-input/1`, 33115 B)

The emitter and checker live in `src/wombmodels/settlement_007.py` (Python standard library
only; no sibling repository is imported or discovered at runtime). Prior `settlement-001`
through `settlement-006` files and modules remain byte-identical and untouched.

## 28-scenario transient bus switching, failover hysteresis & reserve-contention audit

`src/wombmodels/settlement_007.py` runs four existing pure-stdlib dimensionless evaluators
in this repository and emits
[`examples/settlement-007/transient-bus-failover-hysteresis-audit.json`](../examples/settlement-007/transient-bus-failover-hysteresis-audit.json)
(`dimensionless-transient-bus-failover-hysteresis-audit/1`, with every numeric value in
`key_findings` interpolated dynamically from computed metrics):

1. `wombmodels.habitat_interface.habitat_interface` — maps declared dimensionless
   `support_interface` fields across all 28 Moon/Mars transient bus-switching scenarios
   (`14` `moon-subsurface` + `14` `mars-subsurface`), preserving declared present-channel
   `channel_uncertainty` (`26/28` scenarios) and explicit `missing_channels` markers
   (`2/28` scenarios) with zero imputation.
2. `wombmodels.habitat_stress.habitat_stress_matrix` — audits per-channel active failures,
   coincident ledger crossings, and dimensionless `single_station_1x` vs `shared_station_4x`
   contention bookkeeping without emitting any readiness or safety score and without
   computing station-contention rows when `service_fraction` is omitted.
3. `wombmodels.sensor_failover.sensor_failover` — sweeps a bounded dimensionless
   `3 × 3 × 3 = 27`-cell (`81` variant runs) hysteresis and bus-switching matrix over
   `disagreement_threshold ∈ {0.08, 0.12, 0.18}` × `confirmation_samples ∈ {1, 2, 3}` across
   single-outage nominal noise (`noise_sd = 0.02`), repeated multi-outage bus switching at
   nominal noise (`noise_sd = 0.02`), and repeated multi-outage bus switching at elevated
   noise (`noise_sd = 0.05`).
4. `wombmodels.multi_unit_contention._run_experiment` — sweeps `6` bounded dimensionless
   unit backup reserve-capacity cases (`reserve.initial ∈ {0.5, 1.5, 2.0, 3.5}` across
   single-outage and repeated multi-outage bus-switching profiles at fixed canonical
   `shared_reservoir`).

### Transient bus architecture comparison (`28` scenarios, zero missing-channel imputation)

| Category | Scenarios | Nominal | Shortfall | `missing_channel` | Declaring uncertainty | Min `service_fraction` | Max `shortfall_ratio` | Min `4x` eff. service |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `steady_fission` (`43 kWe N+1`) | 2 | 2 | 0 | 0 | 0 | `1.000000` | `0.000000` | `1.000000` |
| `scram_failover` (`24 h` / `48 h` scram) | 8 | 4 | 4 | 0 | 8 | `0.966102` | `0.033898` | `0.864408` |
| `hybrid_peaking` (`20–30 kWe` + PV/batt) | 8 | 6 | 2 | 0 | 8 | `0.896447` | `0.103553` | `0.585788` |
| `pure_pv_storage` (PV + Li-ion + LED) | 8 | 6 | 2 | 0 | 8 | `0.750000` | `0.250000` | `0.000000` |
| `telemetry_dropout` (explicit `missing_channels`) | 2 | 0 | 0 | 2 | 2 | `0.966102` *(1/2 declared)* | `0.062848` | `0.864408` *(1/2 computable)* |

- **Aggregate across all 28 scenarios (`14` Moon, `14` Mars):** `18` `nominal`, `8` `shortfall`,
  `2` `missing_channel`; `26/28` declare present-channel `channel_uncertainty`; over the
  `27/28` scenarios declaring `service_fraction` (never imputing omitted keys),
  `mean_service_fraction = 0.973843`, `min_service_fraction = 0.750000`,
  `max_shortfall_ratio = 0.250000`, and `shared_station_4x` `min_effective_service_fraction = 0.000000`.
- **Zero-imputation telemetry-dropout verification:**
  - `moon-subsurface_fission_43kwe_scram_48h_telemetry_dropout`: omits `atmosphere_crossing`
    and `thermal_crossing`; `service_fraction = 0.966102` is declared so `4x` contention
    (`0.864408`) remains computable while `support_state = "missing_channel"`.
  - `mars-subsurface_hybrid_25kwe_undersized_sensor_dropout`: omits `service_fraction`,
    `thermal_crossing`, and `maintenance_crossing`; `service_fraction` stays `null`,
    `station_contention_not_computable` is preserved (`1` scenario), and aggregate means/minima
    exclude the missing key rather than backfilling zero.

### `sensor_failover` hysteresis & multi-outage sensitivity (`27` cells, `81` variant runs)

- **Permanent latching without recovery hysteresis (`27/27` cells):** Every single cell
  across all 3 profiles stays `100%` latched (`fallback_active = true`) through every
  post-recovery sample after both declared control faults (`t ∈ [4, 7]`, `[16, 18]`) and bus
  outages (`t ∈ [8, 10]` or `[8, 10], [16, 18], [24, 27]`) have ended.
- **Single-outage vs repeated multi-outage divergence at nominal noise (`noise_sd = 0.02`):**
  Zero false alarms occur across all 9 cells (`0` false alarms; `0`, `6`, or `12` missed
  fault samples out of `30` for `confirmation_samples = 1, 2, 3`). Under repeated multi-outage
  switching (`7.0` total outage units vs `5.0` reserve endurance), reserve depletes to `0.0`,
  and the permanently latched controller cannot respond to the later collapse, amplifying
  `max_absolute_bulk_difference` by **`69.830×`** (`0.003840` → `0.268149`).
- **Elevated dimensionless noise (`noise_sd = 0.05`, repeated multi-outage):**

| `disagreement_threshold` | `confirmation_samples` | Detected / `30` | Missed / `30` | False alarms | First latch `t` | Premature latch? | Post-recovery latched | Max bulk diff |
| ---: | ---: | ---: | ---: | ---: | ---: | --- | ---: | ---: |
| `0.08` | `1` | `30` | `0` | `63` | `0.0` | **Yes** | `78/78` | `0.265970` |
| `0.08` | `2` | `24` | `6` | `27` | `0.5` | **Yes** | `78/78` | `0.182637` |
| `0.08` | `3` | `18` | `12` | `12` | `5.0` | No | `78/78` | `0.265970` |
| `0.12` | `1` | `30` | `0` | `24` | `0.5` | **Yes** | `78/78` | `0.182637` |
| `0.12` | `2` | `24` | `6` | `0` | `4.5` | No *(Pareto knee)* | `78/78` | `0.265970` |
| `0.12` | `3` | `18` | `12` | `0` | `5.0` | No | `78/78` | `0.265970` |
| `0.18` | `1` | `30` | `0` | `3` | `4.0` | No | `78/78` | `0.265970` |
| `0.18` | `2` | `24` | `6` | `0` | `4.5` | No *(Pareto knee)* | `78/78` | `0.265970` |
| `0.18` | `3` | `18` | `12` | `0` | `5.0` | No | `78/78` | `0.265970` |

### `multi_unit_contention` reserve-capacity sweep (`6` cases)

| Case | `reserve.initial` | Required for outages | Min reserve | Depleted (`t`) | Isolated `staged` progression | Shared Unit B `staged` progression | Cross-unit propagation | Boundary blind |
| --- | ---: | ---: | ---: | --- | ---: | ---: | ---: | --- |
| `single_outage_tight_reserve_0p5` | `0.5` | `0.8` | `0.00` | Yes (`9.5`) | `0.627544` | `0.262942` | `6/6` | `true` |
| `single_outage_baseline_reserve_2p0` | `2.0` | `0.8` | `1.20` | No | `0.631292` | `0.267183` | `6/6` | `true` |
| `multi_outage_tight_reserve_0p5` | `0.5` | `2.8` | `0.00` | Yes (`9.5`) | `0.557377` | `0.262317` | `6/6` | `true` |
| `multi_outage_mid_reserve_1p5` | `1.5` | `2.8` | `0.00` | Yes (`18.0`) | `0.571852` | `0.266667` | `6/6` | `true` |
| `multi_outage_baseline_reserve_2p0` | `2.0` | `2.8` | `0.00` | Yes (`25.0`) | `0.578409` | `0.266750` | `6/6` | `true` |
| `multi_outage_buffered_reserve_3p5` | `3.5` | `2.8` | `0.70` | No | `0.587983` | `0.266871` | `6/6` | `true` |

Raising multi-outage backup reserve from `0.5` to `3.5` prevents reserve exhaustion and
improves isolated `staged` progression by `+0.030606` (`0.557377` → `0.587983`), yet all
`6/6` sweep points still exhibit `6/6` cross-unit fault propagation
(`max_progression_divergence = 0.157013..0.157951`) and retain
`contention_boundary_blind = true`.

## Weekly operations tasks (`operations-contribution/5`)

| Task ID | Sites | Safety class | Required skills | Hours / week | Longevity hallmarks | `source_ref` |
| --- | --- | --- | --- | ---: | --- | --- |
| `artificial-womb-models:microgravity-contention-sensor-failover-observability` | `deep-space-ship`, `orbital-station` | `S0_software_only` | `data_review_evidence` | `1` | `[]` | `src/wombmodels/multi_unit_contention.py` |
| `artificial-womb-models:parameter-boundary-assumption-audit` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S3_crew_judgement_only` | `data_review_evidence` | `1` | `altered_intercellular_communication` | `THEORETICAL_MODELS.md` |
| `artificial-womb-models:perfusion-exchange-twin-sweeps` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S0_software_only` | `data_review_evidence` | `2` | `altered_intercellular_communication` | `src/wombmodels/whole_path_twin.py` |
| `artificial-womb-models:transient-bus-failover-hysteresis-audit` | 6 enclosed habitats | `S0_software_only` | `data_review_evidence` | `0.5` | `[]` | `src/wombmodels/settlement_007.py` |

- **`capabilities`:** explicitly `[]`.
- **`virtual_cell_tool_hooks`:** omitted (no biological transcriptomic or cellular
  foundation-model inference is modeled in this dimensionless repository).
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
- `habitat-resource-sandbox` — producer of `settlement-operations-scenario/5`, `settlement_007_contract.py`, `transient-bus-womb-input.json`, frozen 5/5 synthetic `deep-space-ship` ledgers, and crew capacity assumptions.
- `regen-workbench` — optional read-only ResearchDesk cataloging counterpart (`wombmodels desk-status`); synthetic outputs are never registered as biological assays.
- `uniStemCourseSimulators` — link-only cross-ledger reconciliation counterpart (`agriculture-construction-habitats` lesson 13).

## CLI reproduction and verification

```bash
# Re-emit to new paths (exclusive destinations)
PYTHONPATH=src python3 -B -m wombmodels.settlement_007 emit \
  --scenario examples/settlement-007/scenario.json \
  --transient-bus-input examples/settlement-007/transient-bus-input.json \
  --audit-out examples/settlement-007/transient-bus-failover-hysteresis-audit.json \
  --out examples/settlement-007/operations-contribution.json \
  --repo-root .

# Verify all Phase-1A pins, deterministic audit & contribution bytes, and schema v5 compliance
PYTHONPATH=src python3 -B -m wombmodels.settlement_007 check

# Validate contribution directly with vendored contract validator
PYTHONPATH=src python3 -B -m wombmodels.settlement_007_contract validate-contribution \
  examples/settlement-007/operations-contribution.json \
  --scenario examples/settlement-007/scenario.json \
  --repo-root .

# Run full clean-checkout test suite with -W error::ResourceWarning
python3 scripts/clean_checkout_tests.py
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `src/wombmodels/settlement_007_contract.py` | 107744 | `90c3245a41067833281c309ffb885be0e30c7be7a5256885f92b5f444c2f511e` |
| `examples/settlement-007/scenario.json` | 16908 | `c116fd948ed6bd31aa4b4f4145330ab20ae06b77cb656273a021050c145ab475` |
| `examples/settlement-007/transient-bus-input.json` | 33115 | `d96def36946ab360e9f4d91e2e9e3c64d39b2a0ef5257f050435f4c9f6529e3b` |
| `examples/settlement-007/transient-bus-failover-hysteresis-audit.json` | 147305 | `21dcbf709260176e50b2c28a685b7e61f672e88590b78b27f4ddb069e7589086` |
| `examples/settlement-007/operations-contribution.json` | 13565 | `31c98a26ee12419a7b8eb9ace4cce139bb6e2eb34dc43433aaf120f4e4f3de8e` |

## Credits and upstream references

- `settlement-operations-scenario/5`, `operations-contribution/5`, and
  `transient-bus-womb-input.json` authored in the owner's synthetic
  `habitat-resource-sandbox` hub.
- Hallmarks of aging taxonomy cited in the scenario contract: López-Otín et al. (2023),
  *Hallmarks of aging: An expanding universe*, *Cell* 186(2):243-278,
  `doi:10.1016/j.cell.2022.11.001`.
- Pure Python standard library only; no sibling code is imported at runtime.
