# T34 anisotropic mechanical boundary-cueing and axis-polarity qualification (2026-12-06)

**Roadmap task:** T34, registered by decision **D22** under uncertainties **U01** / **U04** (*Architecture allocation* and *Support versus organ development*).
**Status:** Qualified as a deterministic, artificially dimensionless software counterexample and operational measurement-requirement addendum. No biological or clinical gate advances; no physiological calibration, tissue-modulus estimate, assay validity, hardware reliability, procurement or external-contact authorization is established.

## Scope and named discriminator

T22 and T23 modeled chamber-wall mechanics strictly as a 1D isotropic scalar Kelvin–Voigt strain and hidden damage. Conceptually motivated by peri-implantation mechanobiology showing that anisotropic uterine compressive force induces localized Collagen IV basement-membrane accumulation that directs anterior visceral endoderm migration and A-P axis orientation (Mikoshiba et al., *Science Advances*, 2026-11-25, see [RECENT_LITERATURE_SCREEN_2026-12-06.md](RECENT_LITERATURE_SCREEN_2026-12-06.md)), alongside Gurhan et al.'s (2026) observation of aberrant peri-implantation extraembryonic wrapping and neural-tube buckling when maternal mechanical/implantation organization is absent, T34 asks:

When unmodified T21 fluidics, unmodified T23 **isotropic mean wall strain** and wall damage, and the complete T24 three-channel specification (`wall_strain`, `deep_receipt_rate`, scalar `progression`) are held **bit-for-bit identical** across worlds on every interface variant, which measurements separate loss of boundary mechanical anisotropy, 90-degree principal-axis misorientation, and intrinsic mechanotransduction impairment?

Four worlds are evaluated on each unmodified T21/T23 interface variant (`living_interface`, `staged`, `synthetic`) across a declared patterning window `[5.0, 15.0)` with anisotropy fraction `0.35`, basement-membrane accumulation rate `0.5`, decay `0.05`, polarity rate `0.4`, and polarity decay `0.02`:

- **`anisotropic_aligned`:** Principal strains `((1 + 0.35) * wall_strain, (1 - 0.35) * wall_strain)` during `[5.0, 15.0)` (positive signed anisotropy), intact mechanotransduction (`gain = 1.0`).
- **`isotropic_matched_mean`:** Principal strains `(wall_strain, wall_strain)` (zero deviatoric anisotropy, identical mean biaxial strain to T23), intact mechanotransduction (`gain = 1.0`).
- **`anisotropic_orthogonal`:** Principal strains `((1 - 0.35) * wall_strain, (1 + 0.35) * wall_strain)` (90-degree rotated principal compression; identical mean strain and identical unsigned anisotropy magnitude to `anisotropic_aligned`), intact mechanotransduction (`gain = 1.0`).
- **`mechanotransduction_impaired`:** Exact same signed biaxial strain tensor as `anisotropic_aligned`, with impaired mechanotransduction (`gain = 0.0`).

The module calls T21's unmodified `_variant_run` and T23's unmodified `_coupled_variant_run`, verifies bit-for-bit preservation of every shared T21 fluidic column, and advances a two-state one-way directional basement-membrane and axis-polarity observer via RK4 substeps. T21, T23, T24, T25, T32 and T33 files remain untouched.

Command:

```sh
PYTHONPATH=src python3 -m wombmodels mechanical-cue-model --config examples/mechanical_cue_fixture.json --out <new-dir>
```

The command preserves exact input bytes as `source_config.json` and publishes 12 trajectory CSVs, `mechanical_cue_summary.csv`, `mechanical_cue_report.json`, `REPORT.md`, `reproduction_plan.json`, and `receipt.json` (17 receipt-declared outputs). Strict verification checks byte integrity only; it does not rerun the model or establish scientific validity.

## Numerical counterexample result

All values are invented dimensionless software quantities.

| Variant | `anisotropic_aligned` polarity | `anisotropic_orthogonal` polarity | `isotropic_matched_mean` polarity | `mechanotransduction_impaired` polarity | Max mean-strain trace error | Antisymmetry error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `living_interface` | `5.187078120313` | `-5.187078120313` | `0.000000000000` | `0.000000000000` | `1.11e-16` | `0.0` |
| `staged` | `4.562781900627` | `-4.562781900627` | `0.000000000000` | `0.000000000000` | `1.11e-16` | `0.0` |
| `synthetic` | `2.833755860574` | `-2.833755860574` | `0.000000000000` | `0.000000000000` | `0.00e+00` | `0.0` |

## Six-pair channel-separation matrix

| Measurement set | Pairs separated | Unresolved blind spot(s) |
| --- | :---: | --- |
| T21 fluidics + T23 isotropic `wall_strain` + T24 3-channel spec | **0 / 6** | Bit-for-bit identical across all four worlds |
| Unoriented `abs_strain_anisotropy` alone | **3 / 6** | Collapses `aligned`, `orthogonal`, and `mechanotransduction_impaired` |
| Signed biaxial `signed_strain_anisotropy` alone | **5 / 6** | Blind to `anisotropic_aligned` vs `mechanotransduction_impaired` (bit-for-bit identical tensor) |
| Unsigned `abs_axis_polarity` alone | **4 / 6** | Blind to `aligned` vs `orthogonal` (exact antisymmetry) and `isotropic` vs `impaired` (both zero) |
| Signed `signed_axis_polarity` alone | **5 / 6** | Blind to `isotropic_matched_mean` vs `mechanotransduction_impaired` (both zero) |
| **Paired `signed_strain_anisotropy` + `signed_axis_polarity`** | **6 / 6** | Separates all four worlds on every interface variant |

## Operational measurement addendum

The report's bounded `measurement_addendum` sits **alongside**, and does not mutate, T24/T25's frozen architecture-discrimination specification or T32/T33 operational addenda. It requires:

1. independently calibrated signed biaxial wall strain metrology (`signed_strain_anisotropy`) anchored to a fixed chamber orientation frame;
2. an independently calibrated same-unit directional embryonic axis-polarity readout (`signed_axis_polarity`) separate from scalar wall strain, bulk delivery and scalar progression.

Isotropic `t23_isotropic_wall_strain_only`, unoriented `abs_strain_anisotropy_only`, and unsigned `abs_axis_polarity_only` are explicitly recorded as `insufficient`. Calibration is required for every operational channel. Every channel price and `total_price` remain `null`. No quote, purchase, procurement route, hardware selection or external engagement is authorized.

## Verification and limits

The canonical bundle publishes 17 receipt-declared outputs and passes `verify-bundle --strict`. Twenty-three regression tests in [tests/test_mechanical_cue.py](tests/test_mechanical_cue.py) cover exact terminal polarities, exact antisymmetry (`0.0`), mean-strain trace conservation (`<= 1.11e-16`), bit-for-bit T21/T23/T24 invariance, exact 0/6, 3/6, 4/6, 5/6 and 6/6 pairwise separation counts, analytic closed-form RK4 agreement across distinct, equal, and zero decay regimes plus fourth-order substep convergence, pinned upstream hash preservation (T23/T24/T25/T32/T33), non-mutating unpriced addendum discipline, malformed/duplicate/boolean/nonfinite/off-grid inputs, work-budget rejection without partial publication, exclusive destinations, deterministic publication, CLI round-trip, strict relocation and tamper rejection.

- Every strain, anisotropy, basement-membrane gradient and axis-polarity value is an invented dimensionless software construct; runtime is not gestational time and no tissue modulus or biological setpoints are assigned.
- The biaxial split and two-state linear ODE are minimal counterexample abstractions, not continuum tissue mechanics or developmental patterning models.
- No biological assay, clinical claim, machine control, procurement, external contact, or G1/G2/G3/other gate movement is made.
