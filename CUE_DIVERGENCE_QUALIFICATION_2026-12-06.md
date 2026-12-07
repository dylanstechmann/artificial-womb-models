# T33 stage-gated developmental-cue and tissue-use divergence qualification (2026-12-06)

**Roadmap task:** T33, registered by decision **D21** under uncertainty **U04** (*Support versus organ development*).
**Status:** Qualified as a deterministic, artificially dimensionless software counterexample and operational measurement-requirement addendum. No biological or clinical gate advances; no physiological calibration, assay validity, hardware reliability, procurement or external-contact authorization is established.

## Scope and named discriminator

T24 established three channels separating the interface variants in the whole-path mechanical twin (`wall_strain`, `deep_receipt_rate`, and scalar `progression`), and T32 established shared-station observability under U10. T33 addresses a separate U04 / T18 competing-failure question (*Tissue use fails despite delivery* and *Missing developmental interactions*), conceptually motivated by recent 2026 literature showing that environmental and mechanical boundary quantities can act as stage-gated developmental-timing or patterning cues (see [RECENT_LITERATURE_SCREEN_2026-12-06.md](RECENT_LITERATURE_SCREEN_2026-12-06.md) — e.g., oxygen-shift limb heterochrony in Zhu et al. 2026, anisotropic compressive axis specification in Mikoshiba et al. 2026, reciprocal stromal CSF3 cueing in Bi et al. 2026, and BMP/metabolic delays in Tan et al. 2026):

When all T21 boundary fluidics, T23 wall channels, T24 scalar progression trajectories, and the **total time-integrated cue dose** are held identical across worlds on every interface variant, which measurements separate stage-gated cue mistiming from intrinsic tissue-use impairment?

Three worlds are evaluated on each unmodified T21/T23 interface variant (`living_interface`, `staged`, `synthetic`) across a declared competence window `[10.0, 20.0)` with cue amplitude `1.0`, overlap fraction `f = 0.4`, maturation rate `0.25`, and maturation decay `0.02`:

- **`matched_baseline` (`aligned_cue_intact_use`):** Cue amplitude `1.0` over `[10.0, 20.0)` (total dose `10.0`), tissue-use efficiency `1.0`.
- **`cue_mistimed` (`stage_gated_cue_mistiming`):** Exact same total cue dose (`10.0`), delivered at amplitude `0.4` over `[10.0, 35.0)` so fraction `0.4` overlaps the competence window `[10.0, 20.0)` and fraction `0.6` arrives after the window closes; tissue-use efficiency `1.0`.
- **`tissue_use_impaired` (`intrinsic_tissue_use_impairment`):** Exact same time-resolved cue trajectory as `matched_baseline` (amplitude `1.0` over `[10.0, 20.0)`, total dose `10.0`), with impaired tissue-use conversion efficiency `0.4`.

The module calls T21's unmodified `_variant_run` and T23's unmodified `_coupled_variant_run`, verifies bit-for-bit preservation of all shared T21 fluidic columns, and advances a one-way stage-gated maturation observer over RK4 substeps. T21, T23, T24, T25 and T32 files remain untouched.

Command:

```sh
PYTHONPATH=src python3 -m wombmodels cue-divergence-model --config examples/cue_divergence_fixture.json --out <new-dir>
```

The command preserves exact input bytes as `source_config.json`; publishes all 9 variant-by-world trajectories, `cue_divergence_summary.csv`, `cue_divergence_report.json`, `REPORT.md`, `reproduction_plan.json`, and `receipt.json` (14 declared outputs). Strict verification checks byte integrity only; it does not rerun the model or establish scientific validity.

## Numerical counterexample result

All values are invented dimensionless software quantities.

| Variant | Total cue dose (all 3 worlds) | `matched_baseline` maturation | `cue_mistimed` maturation | `tissue_use_impaired` maturation | Terminal shortfall | Max linear-scaling error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `living_interface` | 10.0 | 0.760418839989 | 0.304167535996 | 0.304167535996 | 0.456251303993 | `2.78e-16` |
| `staged` | 10.0 | 0.506945893326 | 0.202778357330 | 0.202778357330 | 0.304167535996 | `1.39e-16` |
| `synthetic` | 10.0 | 0.253472946663 | 0.101389178665 | 0.101389178665 | 0.152083767998 | `6.94e-17` |

## Channel-separation matrix

| Measurement set | `matched_baseline` vs `cue_mistimed` | `matched_baseline` vs `tissue_use_impaired` | `cue_mistimed` vs `tissue_use_impaired` | Pairs separated |
| --- | --- | --- | --- | --- |
| T21 boundary fluidics + T23 wall + T24 3-channel spec (`wall_strain`, `deep_receipt_rate`, scalar `progression`) | **no** (bit-for-bit identical) | **no** (bit-for-bit identical) | **no** (bit-for-bit identical) | 0/3 |
| Lumped `cumulative_cue_dose` at terminal time (`10.0`) | **no** (exact conservation) | **no** (exact conservation) | **no** (exact conservation) | 0/3 |
| Time-resolved `cue_level` alone | yes | **no** (bit-for-bit identical) | yes | 2/3 |
| Independent `lineage_maturation` alone | yes | yes | **no** (bit-for-bit identical) | 2/3 |
| Paired `cue_level` + `lineage_maturation` | yes | yes | yes | **3/3** |

## Operational measurement addendum

The report's bounded `measurement_addendum` sits **alongside**, and does not mutate, T24/T25's frozen architecture-discrimination specification. It requires:

1. independently calibrated, stage-clock-synchronized time-resolved cue monitoring (`cue_level`);
2. an independently calibrated same-unit organ/lineage maturation readout (`lineage_maturation`) separate from bulk transfer, wall strain and scalar somatic progression.

Lumped `cumulative_cue_dose` and `t24_scalar_channels_only` are explicitly recorded as `insufficient`. Calibration is required for every operational channel. Every channel price and `total_price` remain `null`. No quote, purchase, procurement route, hardware selection or external engagement is authorized.

## Verification and limits

The canonical bundle publishes 14 receipt-declared outputs and passes `verify-bundle --strict`. Twenty-one regression tests in [tests/test_cue_divergence.py](tests/test_cue_divergence.py) cover exact terminal maturation values and overlap scaling, bit-for-bit T21/T23/T24 invariance, exact cumulative cue dose conservation, single-channel non-identifiability, paired 3/3 separation, analytic closed-form RK4 agreement for zero and nonzero decay plus fourth-order substep convergence, pinned upstream task-hash preservation, non-mutating unpriced addendum discipline, malformed/duplicate/boolean/nonfinite/off-grid/out-of-range inputs, work-budget rejection without partial publication, exclusive destinations, deterministic publication, CLI round-trip, strict relocation and tamper rejection.

- Every time, cue, competence-window, efficiency and maturation quantity is an invented dimensionless software construct; runtime is not gestational time and no biological setpoints are assigned.
- The stage-gated competence window and linear ODE are minimal counterexample abstractions, not mechanistic developmental biology or physiological oxygen/signaling models.
- No biological assay, clinical claim, machine control, procurement, external contact, or G1/G2/G3/other gate movement is made.
