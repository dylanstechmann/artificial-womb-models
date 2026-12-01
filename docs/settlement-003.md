# Settlement-003 operations & longevity contribution (`neonatal-support-research`)

> **AI-assisted personal hobby and learning documentation (agent-run, unreviewed).**
> All weekly task hours, safety-class assignments, dependencies, and longevity links are
> synthetic and illustrative declared assumptions. Strictly dimensionless in-silico
> mathematical modeling and offline evidence-bookkeeping only — no clinical, neonatal,
> medical-device, therapeutic, physiological, biological, wet-lab protocol, habitation,
> or life-support readiness is claimed. `BG-001..015` remain **UNRESOLVED**,
> `sustainability` remains **`not_assessed`**, and integrated `deep-space-ship` remains
> **`exploratory_deferred`**.

## Purpose and provenance

This repository (`artificial-womb-models`) participates in the synthetic cross-repository
`settlement-003` 9-site operations and longevity scenario as zone
`neonatal-support-research`. The canonical scenario contract
(`settlement-operations-scenario/1`) and validator (`settlement_operations.py`) are
vendored byte-exact from the owner's `habitat-resource-sandbox` hub:

- `examples/settlement-003/scenario.json` (`settlement-operations-scenario/1`, byte-exact)
- `src/wombmodels/settlement_operations.py` (vendored pure-stdlib validator/helpers, byte-exact)
- `examples/settlement-003/operations-contribution.json` (`operations-contribution/1`)

The emitter lives in `src/wombmodels/settlement_003.py` (Python standard library only; no
sibling repository is imported or discovered at runtime). It loads and symlink-checks the
vendored `scenario.json`, builds and canonicalizes `operations-contribution/1`, validates
it against the vendored `settlement_operations.validate_contribution`, and writes the
canonical UTF-8 LF JSON exclusively (refusing to overwrite existing files or write through
symlinks).

## Weekly operations tasks

All tasks target the 6 crewed research sites (`earth-subsurface`, `earth-underwater`,
`mars-subsurface`, `moon-subsurface`, `orbital-station`, `sky-island`). Uncrewed
`satellite-platform`, terrestrial farm field site `earth-surface-rural-florida`, and
`exploratory_deferred` `deep-space-ship` carry no `neonatal-support-research` tasks.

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
(`doi:10.1016/j.cell.2022.11.001`), both links are labeled `evidence_level: "in_silico_model"`
under `approach: "organ_replacement_or_perfusion"` and hallmark
`altered_intercellular_communication`:

| Link ID | Approach | Evidence level | `source_ref` | Scope boundary |
| --- | --- | --- | --- | --- |
| `artificial-womb-models:dimensionless-perfusate-boundary-exchange` | `organ_replacement_or_perfusion` | `in_silico_model` | `src/wombmodels/developmental_models.py` | Abstract two-compartment extracellular/perfusate transport and boundary-to-core exchange equations; no clinical, therapeutic, or neonatal hardware claim |
| `artificial-womb-models:dimensionless-spatial-delivery-observability` | `organ_replacement_or_perfusion` | `in_silico_model` | `src/wombmodels/spatial_delivery.py` | Abstract compartment-chain boundary-exchange and internal-delivery observability counterexamples; no clinical, therapeutic, or neonatal hardware claim |

## CLI reproduction and validation

Emit canonical `operations-contribution/1` JSON to a new path (destination is exclusive):

```bash
PYTHONPATH=src python3 -B -m wombmodels emit-settlement-003 \
  --scenario examples/settlement-003/scenario.json \
  --out examples/settlement-003/operations-contribution.json \
  --repo-root .
```

Validate read-only against the portfolio hub validator (from `habitat-resource-sandbox`):

```bash
python3 -B /workspace/habitat-resource-sandbox/settlement_operations.py \
  validate-contribution examples/settlement-003/operations-contribution.json \
  --scenario examples/settlement-003/scenario.json \
  --repo-root .
```

## Pinned SHA-256 digests

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `examples/settlement-003/scenario.json` | 11221 | `c5ec0463af9f6ed752ff8cb39713ca837bd8c80b98f7d0114fa46f3c4c8219c6` |
| `examples/settlement-003/operations-contribution.json` | 6731 | `bd0789fc37a422dac1783e5fe707923926c482c021d02cb4fe57c95dc6e215d3` |
| `src/wombmodels/settlement_operations.py` | 43666 | `fb45a5010c0db2917913efa9fc7dfab8d63b81b9a0612ff7718751b9122ec402` |

## Credits and upstream references

- `settlement-operations-scenario/1` and `operations-contribution/1` contract defined in
  the owner's synthetic `habitat-resource-sandbox` portfolio hub.
- Hallmarks of aging taxonomy cited in the scenario contract: López-Otín et al. (2023),
  *Hallmarks of aging: An expanding universe*, *Cell* 186(2):243-278,
  `doi:10.1016/j.cell.2022.11.001`.
- Link-only counterparts noted in `docs/CROSS_PROJECT_LINKS.md`
  (`habitat-resource-sandbox`, `open-perfusion-rig`, `organoid-oxygen-lab`,
  `regen-workbench`). No sibling code is imported at runtime.
