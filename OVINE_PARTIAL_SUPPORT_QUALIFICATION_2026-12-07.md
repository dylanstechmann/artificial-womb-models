# Ovine partial-support qualification — T36 / D25 (2026-12-07)

## Scope and scientific boundary

This is an AI-assisted, offline, additive **synthetic dimensional Ovis aries partial-fetal-support oxygen/CO2/pressure-flow research twin**. It is not calibrated physiology, a clinical controller, a human-gestation predictor, a source of clinical setpoints or a hardware endpoint. Every parameter and initial value is invented for numerical conditioning. The species and synthetic late-gestation labels are scope declarations, not biological measurements. Dimensional values do not imply clinical relevance. Decision D25 makes this specific source-bounded contract an exception to D24's stop-filter because it adds explicit units, conservation, causal gas/hemodynamics, analytic/refinement checks and exact replay rather than another unmotivated dimensionless observer. It advances no biological or clinical gate.

Runtime remains Python standard library only (`dependencies = []`). Inputs are bounded JSON and cannot select code or a device. The numerical core is `src/wombmodels/ovine_partial_support.py`; the canonical input is `examples/ovine_partial_support_fixture.json`; the CLI is `wombmodels ovine-partial-support-model --config CONFIG --out NEW_DIR`. The public bundle kind is `dimensional_ovine_partial_fetal_support`, with exact-rerun entry `ovine-partial-support/1`. There is no viewer for this milestone; the viewer remains limited to 17 dimensionless kinds.

## Equations and units

The exact unit contract is seconds (`s`), blood volume (`mL`), pressure (`mmHg`), resistance (`mmHg*s/mL`), compliance (`mL/mmHg`), blood flow (`mL/s`), gas content (`mL gas/dL`), gas inventory (`mL gas`), gas rate (`mL gas/s`) and hemoglobin (`g/dL`). Blood inventories exclude the fixed umbilical-circuit volume, which is metadata rather than hidden storage.

For arterial and venous blood volumes `Va` and `Vv`:

```text
C(V)  = C0 * (1 + g * (V / Vref - 1)); C(V) > 0 and V > 0
P(V)  = (V - V_unstressed) / C(V)
D     = Pa - Pv
Qs    = D / Rs
Qu    = (D + P_device) / Ru
Qc    = (-D + P_cardiac) / Rc
dVa/dt = Qc - Qs - Qu
dVv/dt = Qs + Qu - Qc
```

Unsupported reverse flow, nonpositive volume/compliance, negative gas inventory/content, nonfinite state and negative return content fail closed without clipping or publication.

Oxygen content is `C_O2 = 1.34 * Hb * Hill(PO2; P50, n) + alpha * PO2`, in mL O2/dL. Bounded bisection inverts total content to PO2 with explicit bracket, pressure-tolerance, content-tolerance and iteration failures. CO2 content is linear in PCO2; it is not a bicarbonate, buffering, ventilation or acid-base model.

Each advective term is `0.01 * Q * content`, so mL/dL multiplied by mL/s becomes mL gas/s. Cardiac flow advects venous content to the arterial compartment; systemic and umbilical flows advect arterial content to the venous compartment. External fetal/placental metabolism and bounded oxygenator transfer enter the same RK4 schedule as cumulative ledgers:

```text
d(O2a + O2v)/dt   = O2_device - O2_fetal - O2_placental
d(CO2a + CO2v)/dt = CO2_fetal + CO2_placental - CO2_device_removed
```

The reported blood residuals compare each compartment with its initial volume and cumulative transported systemic, umbilical and cardiac blood. The gas residuals are:

```text
R_O2  = O2_total - O2_initial - O2_device + O2_fetal + O2_placental
R_CO2 = CO2_total - CO2_initial - CO2_fetal - CO2_placental + CO2_device_removed
```

The output-only expression `pH_reference - log10(PCO2_venous / PCO2_reference)` never enters a derivative. Zero venous PCO2 yields an explicit undefined value rather than portable nonfinite JSON.

## Integration and numerical outcomes

The implementation uses fixed-step RK4 for all primary and cumulative states, at most 256 substeps per output, at most 50,000 output intervals and at most 2,000,000 total substeps. The terminal interval is shortened to the exact duration when off-grid. Conservation is checked after every substep and at every output.

The focused suite currently contains **20 tests**. Together with the **33** reproduction-harness tests, the command `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest tests.test_ovine_partial_support tests.test_reproduction -v` ran **53 tests in 57.519 seconds: OK**. These tests cover oxygen-content components and inversion round trips, bracket/tolerance/iteration failure, pressure/compliance and supported flow directions, global blood/O2/CO2 identities, source/sink signs, bounded transfer, output-only pH independence, malformed and nonfinite input, fail-closed publication, exclusive destinations, strict verification, CLI round trip, tamper rejection, and fresh/relocated exact replay.

Measured numerical results:

- Canonical maximum absolute residuals (mL): arterial blood **0.0**, venous blood **0.0**, total blood **0.0**, global O2 **1.0707716180738402e-15**, global CO2 **6.426574496089937e-16**. All are below the fixture's `1e-8 mL` tolerance.
- The constant-compliance analytic case matched the numerical trajectory at eight substeps with maximum absolute error **4.6199488679121714e-11** across the compared volume/pressure fields.
- Terminal arterial-volume errors at 1, 2, 4 and 8 substeps were **2.0495733110692527e-07 mL**, **1.2238075441928231e-08 mL**, **7.476330665667774e-10 mL** and **4.6199488679121714e-11 mL**. Successive error ratios were **16.747513289935416**, **16.36909332826459** and **16.182713011381114**, consistent with fourth-order refinement; the final error is below `1e-9 mL`.
- The zero-source, uniform-content equilibrium keeps primary states constant. The canonical run has five output rows at `0.0, 0.1, 0.2, 0.3, 0.35 s`, eight accepted substeps, and nonzero oxygenator O2 addition and CO2 removal with conserved global ledgers.

Integration review found no equation-sign, unit-conversion or conservation defect requiring a numerical correction. The integration pass removed the prior registration TODOs and added literal-false clinical-setpoint metadata plus an explicit dimensional qualification status. The scientific scope remains deliberately synthetic and incomplete.

## Canonical artifact inventory

The canonical source bundle was published at `artifacts/ovine-partial-support-2026-12-07`, then copied to `artifacts/relocated-ovine-2026-12-07/renamed-ovine-partial-support` and the original was removed. Its receipt SHA-256 is `2cdbdc53797950fc6c5949cbb027ec5a8bfd13c9dc2f8875d5e4db10e89ce06d`; input SHA-256 is `d47c2c6b292e57d1416c5fb9cf5285fb96ddf4a203dd17430128a1c28cb3e48d`.

| File | Content | Canonical bytes / SHA-256 |
| --- | --- | --- |
| `input_config.json` | Exact canonical fixture | 2793 / `d47c2c6b292e57d1416c5fb9cf5285fb96ddf4a203dd17430128a1c28cb3e48d` |
| `trajectory.csv` | Dimensional state, pressure/flow and gas trajectory | 3302 / `5696c2c3cbe84de151eb33ebed9723ed937a8816e1ac5d9b4eb18b4f650135fb` |
| `cumulative_ledgers.csv` | Transported blood, gas ledgers and residuals | 1268 / `da35cc0705e7f12adc70efbaf9820e2529a072c6f4ce187ef3e55151c43ed258` |
| `ovine_partial_support_report.json` | Units, integration contract, residuals, final state and limitations | 3139 / `21ead2377785dbe2f3846de23a4e8d87e62db7629f5994e32f065ac09a7591d2` |
| `REPORT.md` | Human-readable equations, residuals and limits | 1563 / `a65f57065ae5a825682471c2f922ce95cae5278a4fb56fd75da9dca8f885639e` |
| `reproduction_plan.json` | `ovine-partial-support/1`, input mapping and dimensional limitations | 1385 / `8219b0d5ab04aa6cf2743d3f371c6ccb5de3c7412b71e303c81915bcc43b23f7` |
| `receipt.json` | Exclusive receipt-last publication and implementation hashes | `2cdbdc53797950fc6c5949cbb027ec5a8bfd13c9dc2f8875d5e4db10e89ce06d` (receipt digest) |

The fresh reproduction report is `artifacts/ovine-partial-support-reproduction-2026-12-07`; the relocated reproduction report is `artifacts/relocated-ovine-2026-12-07/reproduction`. Each has seven declared outputs plus its receipt. Their `reproduction_report.json` SHA-256 is `348416b348a1c66e23270e76ba9ba0c448d10324570b76b138aea476af599e03`, and their receipt SHA-256 is `dfb5bcc558c3f33d7fa340544ae6408c038206d29962a97db90860644991ba9e`.

## Verification and exact replay record

On Python 3.12.3:

1. `wombmodels ovine-partial-support-model --config examples/ovine_partial_support_fixture.json --out artifacts/ovine-partial-support-2026-12-07` published the canonical kind with the input digest above.
2. `wombmodels verify-bundle --bundle artifacts/ovine-partial-support-2026-12-07 --strict --receipt-out artifacts/ovine-partial-support-strict-verification-2026-12-07.json` returned `bytes_verified: true`, **6/6 outputs**, no errors or warnings, `ancestry_resolved: no_parent_declared`, and `scientific_review: not_established_by_this_tool`.
3. `wombmodels rerun-bundle --bundle artifacts/ovine-partial-support-2026-12-07 --out artifacts/ovine-partial-support-reproduction-2026-12-07` returned **`reproduced_exact`**, with implementation match, exact full-inventory match and exact payload match. Its strict verification passed **7/7 outputs**.
4. After copying and renaming the source and deleting the original, strict verification of `artifacts/relocated-ovine-2026-12-07/renamed-ovine-partial-support` again passed **6/6 outputs** with the same receipt digest.
5. `wombmodels rerun-bundle --bundle artifacts/relocated-ovine-2026-12-07/renamed-ovine-partial-support --out artifacts/relocated-ovine-2026-12-07/reproduction` returned **`reproduced_exact`**. Strict verification passed **7/7 outputs** with the same report and receipt digests as the fresh report.
6. `cmp` of fresh versus relocated `reproduction_report.json` succeeded, and `cmp` of fresh versus relocated `receipt.json` succeeded. Focused tests additionally reject a one-byte trajectory mutation and hash-valid `clinical_setpoints: true` metadata tamper before child execution or report publication.

Verification does not itself rerun a model. Exact replay establishes deterministic software output for this implementation and input only; neither verification nor replay establishes source authenticity, physiological validity, scientific review or clinical suitability.

## Limitations and non-advancement

- This is one short, invented numerical fixture, not a fitted or validated ovine physiological model and not a clinical recommendation.
- Linear CO2 content omits bicarbonate, buffering, ventilation and acid-base feedback. The pH surrogate is diagnostic only.
- The model omits growth, organ maturation, shunts, neonatal transition, multi-unit operation, hardware endpoints, empirical fitting and independent scientific review.
- Positive-flow, positive-volume/compliance and nonnegative-content requirements deliberately reject unsupported regimes instead of clipping them into apparently valid physiology.
- The fixed umbilical-circuit volume is metadata only and never contributes to blood conservation.
- Numerical agreement and exact replay qualify only the tested equations, configuration and deterministic artifact behavior. They do not establish accuracy for arbitrary configurations or biological/clinical safety.
- T36 is registered under G3/U05 with dependencies T26 and T35. G3 remains `not_established`; no biological or clinical gate advances, and EVIDENCE.md, observation/source inventories, schemas, visualization code and legacy numerical implementations remain unchanged.


## Governance and inventory closeout

The combined focused command `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest tests.test_ovine_partial_support tests.test_reproduction tests.test_governance_contracts tests.test_program_status tests.test_inventory_audit tests.test_readme_commands tests.test_document_map -v` ran **93 tests in 125.076 seconds: OK**. This covers the 20 focused tests, 33 reproduction tests, governance contracts, program status, inventory audit, README command parity and document-map checks. On the final code/tests before this documentation-only pin refresh, the full working-tree command `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests -v` ran **1280 tests in 573.426 seconds: OK**, with **0 failures, 0 errors and 0 skips**. The isolated command `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/clean_checkout_tests.py` exited **0** after **1280 tests run, OK**: **267 skipped** as expected for local evidence, **1013 passed without skipping**, and no failures or errors. The post-test tree was unchanged and the diff check was clean. These final-code results are preserved here; neither full-suite nor clean-checkout validation was rerun for this documentation/hash-only closeout.

The pre-closeout command `wombmodels audit-inventory --root . --out artifacts/inventory-audit-t36-2026-12-07` completed with `artifacts_directory_consulted: false`, `biological_validation_claim: false` and `scientific_review: not_established_by_this_tool`. It reported **94/94 tracked roadmap pins matched**, **130 unique IDs / 36 tasks** in an acyclic clean roadmap, **70/70 CLI/README commands**, **101 root documents** fully indexed, **113 documents / 823 links / 4 anchors** clean, all schema and internal-reference checks clean, and **0 biological gates advanced**. The pre-existing EVIDENCE.md orphaned rows 71–72 remain reported read-only; EVIDENCE.md was not modified.

The corresponding pre-closeout command `wombmodels verify-bundle --bundle artifacts/inventory-audit-t36-2026-12-07 --strict --receipt-out artifacts/inventory-audit-t36-strict-verification-2026-12-07.json` returned `bytes_verified: true` for **6/6 declared outputs**, with no errors or warnings. The audit bundle receipt SHA-256 is `fdadaecee6d30dac0ec5a8fe5d4e526017a5f43e7747ecf8b626d2c9618edbe4`; `inventory_audit_report.json` SHA-256 is `d034c955e39544948ba87d96a82f264ddeba4cb349e89dbfaabfa60f0f7c171d`.

The pre-closeout assessed-register bundle `artifacts/program-status-t36-2026-12-07` passed strict verification for 6/6 declared outputs before its generated `PROGRAM_STATUS.md` was copied to the repository root. Legacy numerical files remain byte-identical by `git diff --exit-code HEAD -- src/wombmodels/whole_path_twin.py src/wombmodels/exchange.py src/wombmodels/developmental_models.py src/wombmodels/mechanical_twin.py src/wombmodels/shunt_redistribution.py src/wombmodels/numerical_verification.py`.

For the final documentation/hash-only closeout, only the reviewed T36 qualification pin is refreshed. `PROGRAM_STATUS.md` is regenerated through `assess-register` into `artifacts/program-status-t36-doc-closeout-2026-12-07` and strictly verified, and the final inventory bundle is `artifacts/inventory-audit-t36-doc-closeout-2026-12-07`, with strict verification receipt `artifacts/inventory-audit-t36-doc-closeout-strict-2026-12-07.json`. The post-refresh focused governance/status/inventory/reproduction/model check uses the combined 93-test command above with ResourceWarning-as-error. No Python implementation or test logic changes are part of this closeout.
