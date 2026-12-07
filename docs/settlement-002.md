# Settlement-002 multi-site contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All quantities, zones, site profiles, sensitivity flags, service links, and fixture inputs
> are synthetic and illustrative. Strictly non-clinical, dimensionless software modeling
> only — no physical, habitation, life-support, physiological, clinical, neonatal,
> biological, or human-use readiness is claimed. `BG-001..015` remain **UNRESOLVED**,
> integrated `deep-space-ship` remains **deferred**, and `sustainability` remains
> **`not_assessed`** across all 7 modeled sites.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-002` 7-site comparative scenario as zone `neonatal-support-research`
(`evidence_or_dimensionless_only` by design). The canonical scenario contract
(`settlement-scenario/2`) is vendored byte-exact at
`examples/settlement-002/scenario.json`. This repository publishes:

- `examples/settlement-002/contribution.json` (`settlement-contribution/2`)
- `examples/settlement-002/site-sensitivity-matrix.json`
  (`dimensionless-settlement-site-sensitivity-matrix/1`)

The emitter and multi-site sensitivity mapper live in
`src/wombmodels/settlement_multisite.py` (Python standard library only; no sibling
repository is imported or discovered at runtime). It:

1. Reads and validates the vendored `examples/settlement-002/scenario.json` (rejecting
   symlinks, duplicate JSON keys, nonfinite numbers, and malformed schema fields).
2. Runs the existing `wombmodels.habitat_occupancy` rollup over both
   `examples/habitat_occupancy_fixture.json` and
   `examples/habitat_farm_water_fixture.json` without mutating any existing fixture,
   bundle, or pinned digest (including `examples/settlement-001/*`).
3. Builds the 7-site dimensionless gravity, power-outage, and atmosphere-outage
   sensitivity matrix (`site-sensitivity-matrix.json`), explicitly preserving
   `missing_channels`, `undeclared_field_cases`, `channel_uncertainty` (restricted
   strictly to present channels), and unlinked `farm_water_handoff` (`report_sha256: null`),
   while flagging reduced-gravity and microgravity fluid dynamics as unmodeled on Moon,
   Mars, orbital-station, and satellite-platform, and marking uncrewed `satellite-platform`
   as `not_applicable` — with zero cross-site summation and zero readiness percentages.
4. Emits canonical UTF-8 LF `settlement-contribution/2` JSON with all **9** canonical
   resources kept explicitly `status: "not_assessed"` and `value: null` across all **7**
   sites (63 resource entries, 0 imputed dimensional values).

## 7-site applicability and dimensionless sensitivity summary

| Site ID | Tier | Gravity | Applicability | Fluid-dynamics gravity flag | Power / atmosphere-outage boundary |
| --- | --- | ---: | --- | --- | --- |
| `earth-subsurface` | `priority_integrated` | 1.0 g | `applicable` | `earth_1g_dimensionless_reference_only` | Subsurface wall-power/backup-reserve envelope; enclosed scrubber & O2 makeup ledger (dimensionless only) |
| `earth-underwater` | `comparative_exploration` | 1.0 g | `limited_envelope` | `earth_1g_dimensionless_reference_only` | Interruptible surface umbilical power; pressurized subsea atmosphere unintegrated & gas solubility unmodeled |
| `mars-subsurface` | `priority_integrated` | 0.38 g | `limited_envelope` | `unmodeled_reduced_gravity_fluid_dynamics` | Reduced-gravity fluidics unmodeled; thin-CO2 external zero-ambient-O2 boundary & infrequent transfer windows |
| `moon-subsurface` | `priority_integrated` | 0.165 g | `limited_envelope` | `unmodeled_reduced_gravity_fluid_dynamics` | Reduced-gravity fluidics unmodeled; lunar-night extended reserve & external-vacuum atmosphere boundary |
| `orbital-station` | `comparative_exploration` | 0.0 g | `limited_envelope` | `unmodeled_microgravity_fluid_dynamics` | Microgravity two-phase fluidics/degassing unmodeled; intermittent orbital power & unintegrated atmosphere ledger |
| `satellite-platform` | `comparative_exploration` | 0.0 g | `not_applicable` | `not_applicable_uncrewed_microgravity_unmodeled` | Uncrewed/tended platform with eclipse cycling and no crewed medical-research habitat zone |
| `sky-island` | `comparative_exploration` | 1.0 g | `limited_envelope` | `earth_1g_dimensionless_reference_only` | Intermittent wind power & condensation water; high-altitude low-pressure enclosure & unintegrated atmosphere ledger |

- **Deferred site:** `deep-space-ship` remains explicitly deferred pending the five
  physical ledgers recorded in `examples/spaceship-concept-boundary.json`.
- **Non-clinical boundary:** Even on `earth-subsurface` (`applicable` as the 1.0 g
  dimensionless software reference site), physical fluid mechanics, physiological
  calibration, biological safety, and clinical readiness remain unmodeled and
  unassessed.

## Declared services

| Service ID | Direction | Counterpart zone | Status | Scope |
| --- | --- | --- | --- | --- |
| `perfusion_life_support_modeling` | `provides` | `medical-research` | `derived` | Dimensionless 7-site sensitivity matrix plus perfusion/exchange and habitat-occupancy rollup modeling (synthetic non-clinical research only) |
| `power_and_water_utilities` | `needs` | `life-support` | `planned` | Future dimensional power/water utility coupling across crewed sites beyond dimensionless fixtures |
| `air_revitalization` | `needs` | `life-support` | `planned` | Future dimensional O2/CO2 utility coupling across crewed sites beyond synthetic atmosphere markers |
| `oxygen_transport_modeling` | `needs` | `bio-lab` | `planned` | Comparative diffusion-reaction oxygen transport modeling across gravity regimes (non-clinical) |
| `evidence_desk` | `needs` | `medical-research` | `evidence_only` | Cross-study reproducible evidence cataloging and SHA-256 verification (aligned with read-only `desk-status`) |

## CLI reproduction

Emit both canonical JSON outputs to new paths (destinations are exclusive):

```bash
PYTHONPATH=src python3 -B -m wombmodels settlement-multisite \
  --scenario examples/settlement-002/scenario.json \
  --occupancy-fixture examples/habitat_occupancy_fixture.json \
  --farm-water-fixture examples/habitat_farm_water_fixture.json \
  --out examples/settlement-002/contribution.json \
  --matrix-out examples/settlement-002/site-sensitivity-matrix.json
```

Validate read-only against the portfolio hub validator (from `habitat-resource-sandbox`):

```bash
python3 -B /workspace/habitat-resource-sandbox/settlement_multisite.py \
  validate-contribution examples/settlement-002/contribution.json
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `examples/settlement-002/scenario.json` | 9129 | `6ea84242c01b3dfdb44ce62723e6de99651c0ccab531f7f120cfd0ea1b35e9ea` |
| `examples/settlement-002/contribution.json` | 62419 | `ca599c0b51f1be9db316274b100e9c0610dea3498519acfd41bed7e009f41996` |
| `examples/settlement-002/site-sensitivity-matrix.json` | 52608 | `cdf44df15dbd060599d64be785b9b09978948abe2b46e9d914a0eeb33c630f28` |
| `examples/habitat_occupancy_fixture.json` | 9346 | `079db80003857f3edb1c5122bb658f000ce6976901ba232d9cd6584cff1fc168` |
| `examples/habitat_farm_water_fixture.json` | 4946 | `aa4bc797b6f200b1e272f26b826d151a757609de4364885838e6b9a8ea6e40ab` |

## Credits and upstream references

- `settlement-scenario/2` and `settlement-contribution/2` contract defined in the
  owner's synthetic `habitat-resource-sandbox` portfolio hub.
- Link-only shape and modeling counterparts noted in `docs/CROSS_PROJECT_LINKS.md`
  (`habitat-resource-sandbox`, `rural-florida-agriculture`, `organoid-oxygen-lab`,
  `regen-workbench`). No sibling code is imported at runtime.
