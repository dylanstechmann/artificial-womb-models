# T35 vascular shunt-redistribution and edema-masking qualification (2026-12-06)

**Roadmap task:** T35, registered by decision **D23** under uncertainties **U04** / **U05** (*Support versus organ development* and *Transition and late-stage circulatory failure*; closes **Competing Failure #3** in [WHOLE_INTERVAL_INSILICO_DESIGN_2026-10-17.md](WHOLE_INTERVAL_INSILICO_DESIGN_2026-10-17.md)).
**Status:** Qualified as a deterministic, artificially dimensionless software counterexample and operational measurement-requirement addendum. No biological or clinical gate advances; no physiological calibration, hemodynamic flow model, organ-weight estimate, imaging assay validity, hardware reliability, procurement, or external-contact authorization is established.

## Scope and named discriminator

T18 identified four competing failure modes for sustained artificial gestation. Delivery lag was modeled in T19–T21, tissue-use divergence and cue heterochrony in T33, and anisotropic mechanical boundary-cueing in T34. T35 closes the remaining competing failure mode — **vascular/fluid dysfunction (circulatory shunting and edema)** — conceptually motivated by:

- fetal-lamb organ-mass discordance under artificial placenta support despite preserved or elevated body/brain mass (Usuda et al., 2023; brain `1.028x` vs lung `0.810x`, liver `0.704x`, kidney `0.736x`, alongside third-space edema confounding body weight),
- porcine artificial-placenta hydrops and peripheral hemodynamic instability (Charest-Pekeski et al., 2022; Kühle et al., 2024), and
- fetal-sheep MRI evidence of ductus venosus shunting and systemic hyperoxia/acidemia trade-offs under phenylephrine (Minns et al., 2026; see [RECENT_LITERATURE_SCREEN_2026-12-06.md](RECENT_LITERATURE_SCREEN_2026-12-06.md)).

T35 asks: when unmodified T21 fluidics, unmodified T23 wall mechanics, T24's three-channel specification (`wall_strain`, `deep_receipt_rate`, scalar `progression`), **total combined organ/fluid receipt**, and **total apparent somatic mass** are all conserved identically across worlds on every interface variant, which measurements separate balanced perfusion, brain-sparing shunt redistribution, and edema-masked uniform parenchymal hypoperfusion?

Three worlds are evaluated on each unmodified T21/T23 interface variant (`living_interface`, `staged`, `synthetic`) across a declared shunt/fluid-stress window `[10.0, 30.0)` with nominal primary branch weight `w_p = 0.40` (visceral `w_v = 0.60`), shunt shift `delta_w = 0.30`, maturation rate `0.35`, and turnover rate `0.05`:

- **`balanced_perfusion`:** Nominal split `(0.40, 0.60)` between primary (brain-like) and visceral branches; zero third-space edema (`edema_mass == 0.0`).
- **`shunt_redistribution` (*brain-sparing shunt*):** Shifts share `0.30` from the visceral branch to the primary branch during `[10.0, 30.0)` (`c_p = 1.75`, `c_v = 0.50`, zero edema), conserving combined internal receipt `R_p + R_v == deep_receipt_rate` and weighted apparent somatic mass `w_p * M_p + w_v * M_v` to machine precision while driving primary maturation *above* baseline.
- **`edema_masked_hypoperfusion` (*third-space edema masking*):** Reduces effective parenchymal perfusion uniformly across **both** branches by `(0.60 - 0.30) / 0.60 = 0.50` (`c_p = c_v = 0.50`, making `visceral_maturation` bit-for-bit identical to `shunt_redistribution`) while accruing third-space edema from the unperfused `0.50` fraction so that both `total_organ_receipt` and `apparent_mass = w_p * M_p + w_v * M_v + E` match `balanced_perfusion` to machine precision.

The module calls T21's unmodified `_variant_run` and T23's unmodified `_coupled_variant_run`, verifies bit-for-bit preservation of every shared T21 fluidic column, and advances a three-state one-way observer `(primary_maturation, visceral_maturation, edema_mass)` via RK4 substeps. T21, T23, T24, T25, T32, T33, and T34 files remain untouched.

Command:

```sh
PYTHONPATH=src python3 -m wombmodels shunt-redistribution-model --config examples/shunt_redistribution_fixture.json --out <new-dir>
```

The command preserves exact input bytes as `source_config.json` and publishes 9 trajectory CSVs, `shunt_redistribution_summary.csv`, `shunt_redistribution_report.json`, `REPORT.md`, `reproduction_plan.json`, and `receipt.json` (14 receipt-declared outputs). Strict verification checks byte integrity only; it does not rerun the model or establish scientific validity.

## Numerical counterexample result

All values are invented dimensionless software quantities.

| Variant | Balanced `M_p = M_v` | Shunt `M_p` (false reassurance) | Shunt & Edema `M_v` (bitwise equal) | Edema `M_p` | Terminal `edema_fraction` | Max receipt err | Max apparent-mass err |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `living_interface` | `2.943520426347` | `3.969286296603` | `2.259676512843` | `2.259676512843` | `0.232321782918` | `2.22e-16` | `1.78e-15` |
| `staged` | `1.962346950898` | `2.646190864402` | `1.506451008562` | `1.506451008562` | `0.232321782918` | `2.22e-16` | `1.33e-15` |
| `synthetic` | `0.981173475449` | `1.323095432201` | `0.753225504281` | `0.753225504281` | `0.232321782918` | `1.11e-16` | `6.66e-16` |

## Three-pair channel-separation matrix

| Measurement set | Pairs separated | Unresolved blind spot(s) |
| --- | :---: | --- |
| T21 fluidics + T23 wall + T24 3-channel spec (`wall_strain`, `deep_receipt_rate`, `progression`) | **0 / 3** | Bit-for-bit identical across all three worlds |
| Aggregate `total_organ_receipt` + `apparent_mass` | **0 / 3** | Conserved to `<= 1.78e-15` across balanced, shunted, and edematous worlds |
| `primary_maturation` under a deficit-only adequacy floor | **False reassurance** | `shunt_redistribution` sits +34.8% *above* baseline while depleting visceral tissue -23.2% |
| `visceral_maturation` alone | **2 / 3** | Bit-for-bit identical between `shunt_redistribution` and `edema_masked_hypoperfusion` |
| `edema_fraction` alone | **2 / 3** | Bit-for-bit `0.0` in both `balanced_perfusion` and `shunt_redistribution` |
| `organ_asymmetry` (`M_p - M_v`) alone | **2 / 3** | Bit-for-bit `0.0` in both `balanced_perfusion` and `edema_masked_hypoperfusion` |
| **Paired branch-resolved (`primary_maturation`, `visceral_maturation`) + `edema_fraction`** | **3 / 3** | Unambiguously separates all three worlds and attributes shunt redistribution vs edema-masked hypoperfusion on every variant |

## Operational measurement addendum

The report's bounded `measurement_addendum` sits **alongside**, and does not mutate, T24/T25's frozen architecture-discrimination specification or T32/T33/T34 operational addenda. It requires:

1. independently calibrated branch-resolved primary-organ (`primary_maturation`) and visceral-organ (`visceral_maturation`) maturation/perfusion readouts;
2. an independently calibrated third-space fluid-partition readout (`edema_fraction`) separate from apparent somatic weight and bulk receipt.

Aggregate `apparent_mass_and_total_receipt_only` and `organ_asymmetry_only` are explicitly recorded as `insufficient`. Calibration is required for every operational channel. Every channel price and `total_price` remain `null`. No quote, purchase, procurement route, hardware selection, or external engagement is authorized.

## Verification and limits

The canonical bundle publishes 14 receipt-declared outputs and passes `verify-bundle --strict`. Twenty-four regression tests in [tests/test_shunt_redistribution.py](tests/test_shunt_redistribution.py) cover exact terminal primary/visceral/edema values, exact receipt and apparent-mass conservation (`<= 1.78e-15`), bit-for-bit T21/T23/T24 invariance, brain-sparing false reassurance, bit-for-bit blind-spot identities (`shunt == edema` visceral, `balanced == shunt` zero edema, `balanced == edema` zero asymmetry), exact 0/3, 2/3, and 3/3 separation counts, closed-form analytic RK4 agreement for zero and positive turnover plus fourth-order convergence, pinned upstream hash preservation (T23–T25, T32–T34), non-mutating unpriced addendum discipline, malformed/duplicate/boolean/nonfinite/off-grid inputs, work-budget rejection without partial publication, exclusive destinations, deterministic publication, CLI round-trip, strict relocation, and tamper rejection.

- Every perfusion factor, maturation state, apparent mass, and edema fraction is an invented dimensionless software construct; runtime is not gestational time and no hemodynamic or physiological setpoints are assigned.
- The two-branch linear ODE and fluid-partition mass balance are minimal counterexample abstractions, not fetal cardiovascular or Starling-filtration models.
- No biological assay, imaging validation, clinical claim, machine control, procurement, external contact, or G1–G8 gate movement is made.
