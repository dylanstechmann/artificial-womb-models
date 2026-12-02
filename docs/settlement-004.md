# Settlement-004 operations & longevity contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All weekly task hours, safety-class assignments, dependencies, and longevity links are
> synthetic and illustrative declared assumptions. Strictly dimensionless in-silico
> mathematical modeling and offline evidence-bookkeeping only — no clinical, neonatal,
> medical-device, therapeutic, physiological, biological, wet-lab protocol, flight,
> habitation, or life-support readiness is claimed. `BG-001..015` remain **UNRESOLVED**,
> `sustainability` remains **`not_assessed`**, `physical_flight_ready` remains
> **`false`**, and `habitability_assessed` remains **`false`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-004` 9-site, 20-repository operations and longevity scenario as zone
`neonatal-support-research`. The canonical scenario contract
(`settlement-operations-scenario/2`) and contract validator
(`settlement_004_contract.py`) are vendored byte-exact from the owner's
`habitat-resource-sandbox` hub:

- `examples/settlement-004/scenario.json` (`settlement-operations-scenario/2`, byte-exact)
- `src/wombmodels/settlement_004_contract.py` (vendored pure-stdlib validator/helpers, byte-exact)
- `examples/settlement-004/operations-contribution.json` (`operations-contribution/2`)

The emitter lives in `src/wombmodels/settlement_004.py` (Python standard library only; no
sibling repository is imported or discovered at runtime). It loads and symlink-checks the
vendored `scenario.json`, builds and canonicalizes `operations-contribution/2`, validates
it against the vendored `settlement_004_contract.validate_contribution`, and writes the
canonical UTF-8 LF JSON exclusively (refusing to overwrite existing files or write through
symlinks). Prior `settlement-001`, `settlement-002`, and `settlement-003` artifacts and
`src/wombmodels/settlement_operations.py` remain untouched.

## Weekly operations tasks

Both tasks cover the 6 enclosed crewed research habitats (`earth-subsurface`,
`earth-underwater`, `mars-subsurface`, `moon-subsurface`, `orbital-station`, `sky-island`)
**plus** `deep-space-ship` (7 sites total). In `settlement-004`, `deep-space-ship` is
upgraded to `comparative_transit_ledger` in the hub scenario via 5/5 synthetic physical
ledgers (`habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json`)
referenced against `habitat-resource-sandbox/examples/spaceship-concept-boundary.json`,
with `physical_flight_ready: false` and `habitability_assessed: false`. Including
`deep-space-ship` here compares zero-g buoyancy-free boundary-exchange assumptions purely
dimensionlessly without modeling multiphase microgravity fluid dynamics or claiming flight,
habitation, clinical, or biological readiness. Uncrewed `satellite-platform` and
terrestrial farm field site `earth-surface-rural-florida` carry no
`neonatal-support-research` tasks.

| Task ID | Safety class | Required skills | Hours / week | Status | `source_ref` |
| --- | --- | --- | ---: | --- | --- |
| `artificial-womb-models:perfusion-exchange-twin-sweeps` | `S0_software_only` | `data_review_evidence` | `2` | `declared_assumption` | `src/wombmodels/whole_path_twin.py` |
| `artificial-womb-models:parameter-boundary-assumption-audit` | `S3_crew_judgement_only` | `data_review_evidence` | `1` | `declared_assumption` | `THEORETICAL_MODELS.md` |

- **`capabilities`:** explicitly `[]` (this repository supplies no physical performer or
  robotic hardware capacity).
- Both tasks tag longevity hallmark `altered_intercellular_communication` solely to tie
  offline dimensionless boundary-exchange and observability modeling to the portfolio
  hallmarks index.

## Longevity links (dimensionless in-silico modeling only)

Following López-Otín et al. (2023), *Cell* 186(2):243-278
(`doi:10.1016/j.cell.2022.11.001`), both links carry the required `settlement-004` grade
`evidence_depth: "in_silico_or_synthetic_only"` alongside
`evidence_level: "in_silico_model"` under `approach: "organ_replacement_or_perfusion"` and
hallmark `altered_intercellular_communication`:

| Link ID | Approach | Evidence level | Evidence depth | `source_ref` | Scope boundary |
| --- | --- | --- | --- | --- | --- |
| `artificial-womb-models:dimensionless-perfusate-boundary-exchange` | `organ_replacement_or_perfusion` | `in_silico_model` | `in_silico_or_synthetic_only` | `src/wombmodels/developmental_models.py` | Abstract two-compartment extracellular/perfusate transport and boundary-to-core exchange equations (including zero-g buoyancy-free boundary-exchange assumption comparisons); no clinical, therapeutic, or neonatal hardware claim |
| `artificial-womb-models:dimensionless-spatial-delivery-observability` | `organ_replacement_or_perfusion` | `in_silico_model` | `in_silico_or_synthetic_only` | `src/wombmodels/spatial_delivery.py` | Abstract compartment-chain boundary-exchange and internal-delivery observability counterexamples; no clinical, therapeutic, or neonatal hardware claim |

## CLI reproduction and validation

Emit canonical `operations-contribution/2` JSON to a new path (destination is exclusive):

```bash
PYTHONPATH=src python3 -B -m wombmodels emit-settlement-004 \
  --scenario examples/settlement-004/scenario.json \
  --out examples/settlement-004/operations-contribution.json \
  --repo-root .
```

Validate read-only against the portfolio hub validator (from `habitat-resource-sandbox`):

```bash
python3 -B /workspace/habitat-resource-sandbox/settlement_004_contract.py \
  validate-contribution examples/settlement-004/operations-contribution.json \
  --scenario examples/settlement-004/scenario.json \
  --repo-root .
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `examples/settlement-004/scenario.json` | 12094 | `a6294aebab8d506ac3039c3cfb3256060952581cf8ce54d9908264246b12846b` |
| `examples/settlement-004/operations-contribution.json` | 8107 | `0bd1c3d5035e1d9761a36d460bc6471621a3b5f7c22417a46205e53de0aaf23e` |
| `src/wombmodels/settlement_004_contract.py` | 47100 | `79caca0e4e5c874382bf08ba822a8ce6b73cd934e2cd99ef1244705afa416a47` |

## Credits and upstream references

- `settlement-operations-scenario/2` and `operations-contribution/2` contract defined in
  the owner's synthetic `habitat-resource-sandbox` portfolio hub (including
  `habitat-resource-sandbox/examples/spaceship-concept-boundary.json` and
  `habitat-resource-sandbox/examples/settlement-004/deep-space-ship-ledgers-v2.json`).
- Hallmarks of aging taxonomy cited in the scenario contract: López-Otín et al. (2023),
  *Hallmarks of aging: An expanding universe*, *Cell* 186(2):243-278,
  `doi:10.1016/j.cell.2022.11.001`.
- Link-only counterparts noted in `docs/CROSS_PROJECT_LINKS.md`
  (`habitat-resource-sandbox`, `open-perfusion-rig`, `organoid-oxygen-lab`,
  `regen-workbench`). No sibling code is imported at runtime.
