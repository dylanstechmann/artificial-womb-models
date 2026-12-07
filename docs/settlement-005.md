# Settlement-005 operations & longevity contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All weekly task hours, safety-class assignments, dependencies, and longevity links are
> synthetic and illustrative declared assumptions. Strictly dimensionless in-silico
> mathematical modeling and offline evidence-bookkeeping only; runtime is never equated
> with gestational time. No clinical, neonatal, IVF, medical-device, therapeutic,
> physiological, biological, wet-lab protocol, flight, habitation, or life-support
> readiness is claimed. `BG-001..015` remain **UNRESOLVED**, `sustainability` remains
> **`not_assessed`**, `physical_flight_ready` remains **`false`**, and
> `habitability_assessed` remains **`false`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-005` 9-site, 14-active-repository (10-zone) operations and longevity scenario
as zone `neonatal-support-research`. Six repositories pruned between `settlement-004` and
`settlement-005` are recorded read-only in `scenario.retired_repos` for audit lineage and
are disallowed from live dependencies. The canonical scenario contract
(`settlement-operations-scenario/3`) and contract validator
(`settlement_005_contract.py`) are vendored byte-exact from the owner's
`habitat-resource-sandbox` hub:

- `examples/settlement-005/scenario.json` (`settlement-operations-scenario/3`, byte-exact)
- `src/wombmodels/settlement_005_contract.py` (vendored pure-stdlib validator/helpers, byte-exact)
- `examples/settlement-005/operations-contribution.json` (`operations-contribution/3`)

The emitter lives in `src/wombmodels/settlement_005.py` (Python standard library only; no
sibling repository is imported or discovered at runtime). It loads and symlink-checks the
vendored `scenario.json`, rejects duplicate JSON keys and non-finite numbers, builds and
canonicalizes `operations-contribution/3`, validates it against the vendored
`settlement_005_contract.validate_contribution`, and writes the canonical UTF-8 LF JSON
exclusively (refusing to overwrite existing files or write through symlinks). Prior
`settlement-001`, `settlement-002`, `settlement-003`, and `settlement-004` artifacts along
with `src/wombmodels/settlement_operations.py`, `src/wombmodels/settlement_004_contract.py`,
and `src/wombmodels/settlement_004.py` remain untouched.

## Weekly operations tasks

The two baseline tasks cover the 6 enclosed crewed research habitats (`earth-subsurface`,
`earth-underwater`, `mars-subsurface`, `moon-subsurface`, `orbital-station`, `sky-island`)
**plus** `deep-space-ship` (7 sites total). `settlement-005` adds a third
`S0_software_only` task across the two crewed microgravity sites (`orbital-station` and
`deep-space-ship`) backed by existing pure-stdlib modules
(`src/wombmodels/multi_unit_contention.py` and `src/wombmodels/sensor_failover.py`) to
model dimensionless multi-unit shared-reservoir contention and independent-sensor
failover observability counterexamples.

In `settlement-005`, `deep-space-ship` remains in `comparative_transit_ledger` bookkeeping
via the frozen 5/5 synthetic physical ledgers
(`habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json`)
referenced against `habitat-resource-sandbox/examples/spaceship-concept-boundary.json`,
with `physical_flight_ready: false` and `habitability_assessed: false`. Including
`orbital-station` and `deep-space-ship` compares zero-g buoyancy-free boundary-exchange,
shared-reservoir contention, and sensor-failover observability assumptions purely
dimensionlessly without modeling multiphase microgravity fluid dynamics or claiming
hardware alarm qualification, flight, habitation, clinical, or biological readiness.
Uncrewed `satellite-platform` and terrestrial farm field site
`earth-surface-rural-florida` carry no `neonatal-support-research` tasks.

| Task ID | Sites | Safety class | Required skills | Hours / week | Longevity hallmarks | `source_ref` |
| --- | --- | --- | --- | ---: | --- | --- |
| `artificial-womb-models:perfusion-exchange-twin-sweeps` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S0_software_only` | `data_review_evidence` | `2` | `altered_intercellular_communication` | `src/wombmodels/whole_path_twin.py` |
| `artificial-womb-models:parameter-boundary-assumption-audit` | 6 enclosed habitats + `deep-space-ship` (7 sites) | `S3_crew_judgement_only` | `data_review_evidence` | `1` | `altered_intercellular_communication` | `THEORETICAL_MODELS.md` |
| `artificial-womb-models:microgravity-contention-sensor-failover-observability` | `orbital-station`, `deep-space-ship` (2 microgravity sites) | `S0_software_only` | `data_review_evidence` | `1` | `[]` | `src/wombmodels/multi_unit_contention.py` (paired with `src/wombmodels/sensor_failover.py`) |

- **`capabilities`:** explicitly `[]` (this repository supplies no physical performer or
  robotic hardware capacity).
- All tasks carry `status: "declared_assumption"`.

## Live dependencies (active repositories only)

Retired `settlement-004` bio-lab repositories (`open-perfusion-rig`,
`organoid-oxygen-lab`) are dropped from live dependencies and remain read-only in
`scenario.retired_repos`. `operations-contribution/3` links strictly to active
`settlement-005` repositories:

- `bioprinting-workbench` — active bio-lab counterpart for comparative dimensionless
  Krogh/slab oxygen and nutrient transport equations (no bioprinting parameters, wet-lab
  protocol, or clinical claim imported).
- `habitat-resource-sandbox` — producer of the vendored `settlement-operations-scenario/3`
  contract, `settlement_005_contract.py` validator, frozen 5/5 synthetic `deep-space-ship`
  ledgers, and crew capacity assumptions.
- `regen-workbench` — optional read-only ResearchDesk evidence-cataloging counterpart
  (`wombmodels desk-status`); synthetic outputs are never registered as biological assays.
- `uniStemCourseSimulators` — link-only cross-ledger reconciliation counterpart
  (`agriculture-construction-habitats` lesson 13) for keeping separate clocks, ledgers,
  and review statuses distinct.

## Longevity links and candidate-intake boundary

Following López-Otín et al. (2023), *Cell* 186(2):243-278
(`doi:10.1016/j.cell.2022.11.001`), both longevity links stay strictly on
`altered_intercellular_communication` under `approach: "organ_replacement_or_perfusion"`
with `evidence_level: "in_silico_model"`,
`evidence_depth: "in_silico_or_synthetic_only"`, and
`owner_review_status: "not_applicable_synthetic_or_curriculum"`:

| Link ID | Approach | Evidence level | Evidence depth | Owner review status | `source_ref` |
| --- | --- | --- | --- | --- | --- |
| `artificial-womb-models:dimensionless-perfusate-boundary-exchange` | `organ_replacement_or_perfusion` | `in_silico_model` | `in_silico_or_synthetic_only` | `not_applicable_synthetic_or_curriculum` | `src/wombmodels/developmental_models.py` |
| `artificial-womb-models:dimensionless-spatial-delivery-observability` | `organ_replacement_or_perfusion` | `in_silico_model` | `in_silico_or_synthetic_only` | `not_applicable_synthetic_or_curriculum` | `src/wombmodels/spatial_delivery.py` |

**Explicit non-overclaiming boundary on developmental/acute-cannulation candidate files:**
Two unreviewed candidate observation files in `config/observations/` are intentionally
excluded from aging-hallmark links and noted explicitly in `longevity_note`:

- `config/observations/eixarch_2026_ep09_20_il6_candidate.json` (unreviewed qualitative
  poster summary of acute 0–144 h post-cannulation preterm ovine serum IL-6 during fetal
  liquid incubator support) is excluded from `chronic_inflammation`.
- `config/observations/holm_2017_term_amino_acid_concentrations_candidate.json`
  (unreviewed cross-sectional term human pregnancy maternal and umbilical vessel
  amino-acid concentration summaries at planned cesarean delivery) is excluded from
  `deregulated_nutrient_sensing`.

## CLI reproduction and validation

Emit canonical `operations-contribution/3` JSON to a new path (destination is exclusive):

```bash
PYTHONPATH=src python3 -B -m wombmodels emit-settlement-005 \
  --scenario examples/settlement-005/scenario.json \
  --out examples/settlement-005/operations-contribution.json \
  --repo-root .
```

Validate read-only against the vendored `settlement_005_contract.py` validator:

```bash
PYTHONPATH=src python3 -B -m wombmodels.settlement_005_contract \
  validate-contribution examples/settlement-005/operations-contribution.json \
  --scenario examples/settlement-005/scenario.json \
  --repo-root .
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `examples/settlement-005/scenario.json` | 15581 | `0be359efe13d7fd471f9e825d8a384507638dda0080895e984ff94ad61611217` |
| `examples/settlement-005/operations-contribution.json` | 11206 | `022cd17360339b752534eebf11821ed5fb1bf3590150c2198b93210f64ecd231` |
| `src/wombmodels/settlement_005_contract.py` | 66976 | `e7835fac2ac0c7d4af753f0c92c229546ca0ee2c5e6a015a1b4ac8db3dfd5607` |

## Credits and upstream references

- `settlement-operations-scenario/3` and `operations-contribution/3` contract defined in
  the owner's synthetic `habitat-resource-sandbox` portfolio hub (retaining frozen
  `settlement-004` references `habitat-resource-sandbox/examples/spaceship-concept-boundary.json`
  and `habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json`).
- Hallmarks of aging taxonomy cited in the scenario contract: López-Otín et al. (2023),
  *Hallmarks of aging: An expanding universe*, *Cell* 186(2):243-278,
  `doi:10.1016/j.cell.2022.11.001`.
- Link-only active counterparts (`bioprinting-workbench`, `habitat-resource-sandbox`,
  `regen-workbench`, `uniStemCourseSimulators`) documented alongside cross-project
  boundaries in `docs/CROSS_PROJECT_LINKS.md`. No sibling code is imported at runtime.
