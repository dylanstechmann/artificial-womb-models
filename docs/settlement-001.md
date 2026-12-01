# Settlement-001 contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All quantities, zones, service links, and fixture inputs are synthetic and illustrative.
> Strictly non-clinical, dimensionless software bookkeeping only — no physical,
> habitation, life-support, physiological, clinical, neonatal, biological, or human-use
> readiness is claimed. `BG-001..015` remain **UNRESOLVED** and `sustainability` remains
> **`not_assessed`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-001` scenario as zone `neonatal-support-research` (site `earth-subsurface`).
The canonical scenario contract (`settlement-scenario/1`) is vendored byte-exact at
`examples/settlement-001/scenario.json`, and this repository's contribution
(`settlement-contribution/1`) is published at
`examples/settlement-001/contribution.json`.

The emitter and bridge live in `src/wombmodels/settlement.py` (Python standard library
only; no sibling repository is imported or discovered at runtime). The bridge:

1. Reads and validates the vendored `examples/settlement-001/scenario.json` (rejecting
   symlinks, duplicate keys, nonfinite numbers, and malformed schema fields).
2. Runs the existing `wombmodels.habitat_occupancy` rollup over both
   `examples/habitat_occupancy_fixture.json` and
   `examples/habitat_farm_water_fixture.json` without modifying any existing fixture
   bundle or pinned digest.
3. Summarizes preserved missing-channel markers, undeclared ledger field markers (with
   affected case indices), declared per-channel uncertainty markers (restricted strictly
   to present channels), and the unlinked `farm_water_handoff` shape reference
   (`report_sha256: null`), keeping every site and fixture separate without cross-site
   summation.
4. Emits the canonical UTF-8 LF `settlement-contribution/1` JSON (and optionally a
   receipt-backed `dimensionless_settlement_perfusion_bridge` bundle verifiable via
   `wombmodels verify-bundle --strict`).

## Non-clinical and dimensionless boundary

- Every numerical entry in `examples/habitat_occupancy_fixture.json`,
  `examples/habitat_farm_water_fixture.json`, and `examples/exchange_fixture.json` is an
  invented **dimensionless** software quantity, not a calibrated physical or clinical
  measurement.
- Dimensionless software quantities are never promoted into dimensional daily habitat
  resource budgets or clinical patient allocations. Accordingly, all **9** canonical
  settlement resources (`electricity_kwh_per_day`, `water_l_per_day`, `floor_area_m2`,
  `crew_hours_per_day`, `robot_hours_per_day`, `drone_flight_minutes_per_day`,
  `oxygen_kg_per_day`, `consumables_kg_per_day`, `food_kcal_per_day`) are emitted with
  `status: "not_assessed"` and `value: null`, while each entry's `basis` records the
  live rolled-up interface context and why the resource is not imputed.
- No readiness percentage, biological safety score, physiological setpoint, device
  specification, or human gestation prediction is computed.

## Declared services

| Service ID | Direction | Counterpart zone | Status | Scope |
| --- | --- | --- | --- | --- |
| `perfusion_life_support_modeling` | `provides` | `medical-research` | `derived` | Dimensionless perfusion, exchange, and habitat-occupancy support-interface rollup modeling (synthetic research only) |
| `power_and_water_utilities` | `needs` | `life-support` | `planned` | Future dimensional power/water utility coupling beyond dimensionless interface fixtures |
| `air_revitalization` | `needs` | `life-support` | `planned` | Future dimensional O2/CO2 utility coupling beyond synthetic `oxygen_makeup_enabled` / atmosphere markers |
| `oxygen_transport_modeling` | `needs` | `bio-lab` | `planned` | Comparative diffusion-reaction oxygen transport modeling counterpart (non-clinical) |
| `evidence_desk` | `needs` | `medical-research` | `evidence_only` | Cross-study reproducible evidence cataloging and SHA-256 verification (aligned with read-only `desk-status`) |

## CLI reproduction

Emit the canonical contribution JSON to a new path (destinations are exclusive):

```bash
PYTHONPATH=src python3 -B -m wombmodels settlement-contribution \
  --scenario examples/settlement-001/scenario.json \
  --occupancy-fixture examples/habitat_occupancy_fixture.json \
  --farm-water-fixture examples/habitat_farm_water_fixture.json \
  --out examples/settlement-001/contribution.json
```

Optionally publish a full receipt-backed bridge bundle (with `settlement_bridge_summary.json`,
`settlement_bridge_fixtures.csv`, `contribution.json`, `REPORT.md`,
`reproduction_plan.json`, and `receipt.json`) and verify it strictly:

```bash
PYTHONPATH=src python3 -B -m wombmodels settlement-contribution \
  --scenario examples/settlement-001/scenario.json \
  --occupancy-fixture examples/habitat_occupancy_fixture.json \
  --farm-water-fixture examples/habitat_farm_water_fixture.json \
  --bundle-out artifacts/settlement-001-bridge-v1
PYTHONPATH=src python3 -B -m wombmodels verify-bundle \
  --bundle artifacts/settlement-001-bridge-v1 --strict
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `examples/settlement-001/scenario.json` | 6432 | `7f0afd3e4553a3ba2560fba8256aba6ba68c4c8fb0c75b495e51cb2317f73e00` |
| `examples/settlement-001/contribution.json` | 10752 | `ceb2d955c49c32d6a346d26715bfd22744e2947ce6799ed0f86464675a0eab14` |
| `examples/habitat_occupancy_fixture.json` | 9346 | `079db80003857f3edb1c5122bb658f000ce6976901ba232d9cd6584cff1fc168` |
| `examples/habitat_farm_water_fixture.json` | 4946 | `aa4bc797b6f200b1e272f26b826d151a757609de4364885838e6b9a8ea6e40ab` |

## Credits and upstream references

- `settlement-scenario/1` and `settlement-contribution/1` contract defined in the
  owner's synthetic `habitat-resource-sandbox` portfolio hub.
- Link-only shape and modeling counterparts noted in `docs/CROSS_PROJECT_LINKS.md`
  (`habitat-resource-sandbox`, `rural-florida-agriculture`, `organoid-oxygen-lab`,
  `regen-workbench`). No sibling code is imported at runtime.
