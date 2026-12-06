# Frontier versus established

**Date:** 2026-12-06

This boundary separates reproduced software behavior from biological evidence and the long-term research ambition. It records local, AI-assisted software validation; it is not an independent scientific review.

## Established: reproduced software behavior only

As of 2026-11-27, the following software behavior was reproduced locally. The earlier pre-merge runs and final post-merge checks are separate evidence records.

### Earlier pre-merge full-suite and acceptance runs

- The full **812-test** suite passed on **Python 3.10.22**, **Python 3.12.16**, and **Python 3.13.18** before the origin merge.
- On each of Python 3.10.22 and 3.13.18, that interpreter freshly generated both supported dimensionless bundle kinds: `synthetic_exchange_software_fixture` and `synthetic_exchange_observability_diagnostic`.
- Same-interpreter fresh and relocated reruns returned `reproduced_exact`. Simulation ancestry was `no_parent_declared`; identifiability ancestry was `resolved`. Complete fresh and relocated reproduction-report directories matched byte-for-byte.
- Strict verification rejected a one-byte mutation in each supported source bundle kind with exit status 1. Rerun preflight rejected each mutated source with exit status 2 and did not publish an output.
- An earlier pre-merge clean-checkout run also completed all 812 tests with **207 expected local-evidence skips** and **605 non-skipped tests**, with no failures. This historical result is retained separately from the final post-merge run below.

### Final post-merge validation at `aa39b1e`

At merge commit `aa39b1e414ba3003dff7911c510e729209202af4`:

- Focused compatibility suites of **55 tests** passed on **Python 3.10.22** and **Python 3.13.18**. These were focused post-merge runs, not claims that the full 812-test suite was rerun on those interpreters after merging.
- A merged compatibility/viewer suite of **66 tests** passed on **Python 3.12.16**.
- The final clean-checkout validation ran **812 tests** with **207 expected local-evidence skips** and **605 non-skipped tests**, with no failures. This checks the tracked-file view at the merge commit without requiring untracked local evidence.

These results establish bounded software determinism, receipt/file integrity, declared ancestry handling, and mutation detection for the tested implementation and inputs. They do not establish numerical or scientific validity beyond those explicit software checks. Command records and receipt hashes are retained in ignored local evidence under `artifacts/m5-interpreter-compatibility-2026-11-27/`. **GitHub Actions was not run**; local execution does not establish CI success.

## Frontier and open work

- Biological evidence mapping remains open research work: source coverage, transcription, comparability, developmental continuity, species boundaries, review status, and evidence gaps must remain distinct.
- Complete human ectogenesis, including development from IVF through birth outside a human uterus, remains the long-term ambition rather than an established capability.
- Synthetic dimensionless fixtures are not biological assays. Evidence-ledger entries, source audits, model outputs, and passing tests must not be concatenated into a claim of complete gestation or clinical benefit.
- **No biological validation, physiological calibration, clinical readiness, or human gestation prediction is established.**

## Update when evidence changes

Update this document when evidence changes, and change the date with each substantive revision. Link the new evidence or exact software validation record, identify who reviewed it, and keep synthetic software results separate from biological observations. Re-run the relevant tracked-file and compatibility checks when the software boundary changes. Move a frontier item only when the new evidence directly supports that specific claim; additional tests or bundle hashes alone cannot establish biological validation or clinical readiness.

## Update — verification receipts (2026-11-27, agent-run)

`bundle_verification.py` gained `verification_receipt(directory, *, strict)`
and a small CLI. The supported `wombmodels verify-bundle` command now accepts
`--receipt-out NEW_FILE`; its default JSON report on stdout is unchanged. Both
CLIs share deterministic receipt serialization and exclusive publication. The
wrapper takes bundle kind and declared/verified counts from the single
`verify_bundle` inventory, records no timestamps, and leaves `verify_bundle`
and published bundle formats unchanged. Each CLI returns 0 for verified bytes
and 1 after publishing an integrity-failure receipt; invalid input or output
paths return 2. JSON files are staged beside an external destination and
published with an atomic, exclusive hard link. Internal, existing and symlink
output paths are refused without overwriting their targets.

Receipts are deterministic for repeated verification at one path with the
same bundle bytes and interpreter. The recorded input path is location
metadata: a relocated bundle still verifies, but its complete receipt is not
claimed to be location-independent. For the same relocated directory name,
the embedded verification reports match and only `directory` differs.

Fresh native Python 3.12.16 validation, with bytecode disabled and
`ResourceWarning` treated as an error:

- `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -B -W error::ResourceWarning -m unittest discover -s tests -p 'test_bundle_verification.py' -v`: **36 tests passed**.
- `PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=src .venv/bin/python -B -W error::ResourceWarning -m unittest discover -s tests`: **826 tests passed**, with no skips in the local-evidence-equipped working tree.
- `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -B scripts/clean_checkout_tests.py`: **826 tests**, **207 expected local-evidence skips**, **619 non-skipped tests**, and no failures.
- Direct supported and module CLI checks returned **0** for a valid bundle,
  **1** for an integrity failure with a receipt, and **2** for existing,
  internal and symlink destinations; both interfaces produced byte-identical
  receipts, and relocation behavior matched the focused test above.

These are receipt/file-integrity, ancestry, environment and publication checks
only. They do not rerun a model and establish no numerical, physiological,
biological or clinical validation, identifiability or readiness.

## Update — synthetic habitat support-interface contract (2026-11-28, agent-run)

`src/wombmodels/habitat_interface.py` adds a bounded, offline consumer for one
explicit-path JSON document shaped like the habitat-resource-sandbox
site-comparison export. It maps only declared dimensionless fields — per-site
service fractions, reserve-crossing flags, shortfall ratios and invented
atmosphere/thermal/maintenance crossing flags — into a station-level
bookkeeping summary. It imports no habitat code, discovers no sibling
repository, converts no units and does not interpret the sibling autonomy or
occupancy ledgers.

The input contract is `synthetic-habitat-support-interface-input/1` with
`source_schema: synthetic-habitat-site-comparison/1`. It rejects symlinked,
non-regular, oversized, duplicate-key and nonfinite input, requires unique
scenario names, and publishes an exclusive bundle with the exact input,
summary, site CSV, report and receipt. The command is
`wombmodels habitat-interface INPUT --out NEW_DIR`.

Established: local software behavior only — deterministic publication, mapping
arithmetic, malformed-input rejection and bundle verification. Open: no real
coupling to a habitat model, no shared scheduler, controller or data pipeline,
no validated habitat data, no life-support validation, no culture-chamber
specification and no biology. Habitat atmosphere, thermal and maintenance
ledgers remain invented schedules.

Fresh Python 3.12.3 validation:

- `PYTHONPATH=src python3 -B -m unittest discover -s tests -v`: **855 tests passed**.
- `PYTHONPATH=src python3 -B -m unittest discover -s tests -p test_habitat_interface.py -v`: **25 tests passed**.
- `python3 -B scripts/clean_checkout_tests.py`: **855 tests**, **207 expected local-evidence skips**, no failures.
- Fixture run summary `support_interface_summary.json` SHA-256: `e02321e549dbccbaa2e5aeec17994d63614287e250d63aea3ab7d96b3925fd09`.

## Update — T33–T35 discriminators, late-2026 source audits, measurement ledger & viewer/rerun parity (2026-12-06, agent-run)

Three dimensionless competing-failure counterexample modules (**T33** `cue-divergence-model`, **T34** `mechanical-cue-model`, **T35** `shunt-redistribution-model`) closed the in silico T18 competing-failure register alongside T32 under Decision **D24** (which freezes further unmotivated dimensionless toy modules). `visualize-twin` now renders multi-world T33/T34/T35 bundles offline, and `rerun-bundle` reproduces T32–T35 bundles byte-for-byte in scrubbed isolated subprocesses while keeping M5 `simulate/1` and `identifiability/1` contracts and `0/1/2` exit codes unchanged. A pure verification and consolidation rollup (`wombmodels measurement-ledger`, bundle kind `dimensionless_measurement_ledger`, zero new physics) strictly verifies five upstream receipt-backed bundles (`T25` + `T32–T35`), confirms none mutates `T24/T25` or computes prices, and emits one consolidated 12-required / 13-excluded-or-insufficient unpriced measurement-capability ledger (`all_prices_null = true`, `procurement_authorized = false`).

Three offline SHA-256-pinned primary-source audit modules (`audit-kosaka-source` for Kosaka et al. 2025 `PMC13608272`, `audit-minns-source` for Minns et al. 2026 `PMC13669406`, and `audit-machrafi-source` for Machrafi et al. 2026 `PMC13607996` + `S4.xlsx` `N = 88` first-trimester human paired umbilical-vein Doppler, exposing spreadsheet bug `H43 = D43-E36`), candidate review packets (`GSE263528` → Bi et al. 2026, Nov 2026 mouse *ex utero* preprints, late-2026 OA/CFD metadata screens), the Month-2 held portfolio review (`INTEGRATED_PORTFOLIO_REVIEW_2026-12-06.md`), and the unsent v2 T06 draft (`UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md`) were added as AI-assisted candidate records. All raw XML/XLSX source bytes remain in untracked local `artifacts/` and are never committed to Git; `EVIDENCE.md` remains untouched pending human review.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,098 tests passed** (`231.173s`, 0 skips in the local-evidence-equipped working tree).
- `python3 -B scripts/clean_checkout_tests.py`: **1,098 tests** (`86.972s`), **219 expected `@requires_local_evidence` skips**, **879 non-skipped tests**, and no failures.
- `.github/workflows/tests.yml` was extended additively for T35 `visualize-twin`, fresh and relocated `rerun-bundle` exact-byte `cmp` checks, and end-to-end `T24 → T25 + T32–T35 → measurement-ledger` strict verification; the exact 19-command shell pipeline passed locally (`CI_WAVE3_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Canonical `measurement-ledger` bundle (`artifacts/measurement-ledger-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs); `measurement_ledger_report.json` SHA-256 `cc8ef31cfb8ef49f3e39815029227b0d60c90ca5a3a9c710461b98aa82b8f471`.

Established: local software determinism, receipt/file integrity, arithmetic source-cell auditing, and strict unpriced ledger consolidation only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.**

## Update — Wave 4: late-2026 primary audits, full D12 `rerun-bundle` parity & `audit-inventory` rollup (2026-12-06, agent-run)

Honoring Decision **D24** (zero new dimensionless physics models; no synthetic task `T36`), Wave 4 added three verification and primary-source upgrades:

- **Late-Nov/Dec 2026 primary-source audits (`DEC_2026_MECHANOBIOLOGY_PERFUSION_AND_AP_AUDIT_2026-12-06.md`):** offline SHA-256-pinned forensic extractor `audit-loza-source` (`src/wombmodels/loza_source.py`) for Loza et al. (*Pregnancy*, 2026-08-25, `PMC13505339`, `CC BY-NC 4.0`, XML retained locally only — extracting all 30 literal Table 1 cells across `n = 5` term human placental perfusions, the complete `7 → 5 + 2` disposition, asymmetric maternal sampling in Trials 4–5 only, missing Fig. 3 time points, and missing antipyrine/volume tables), plus locally pinned metadata/inventories for Mikoshiba et al. (*Science Advances*, 2026-11-27, `PMC13801654`, `CC BY 4.0`, anisotropic uterine compression directing mouse AVE migration via Collagen IV, directly grounding T34) and the Dec 2026 AP/embryo addendum (Wu et al. *Nature* 2026, Kading/Roy *ASAIO J* 2026-12-01, Li/Fusch *Biomed Microdevices* 2026-09-01, Römer/Ophelders *Front Physiol* `PMC13635895`).
- **Full core D12 `rerun-bundle` parity (`src/wombmodels/reproduction.py`, `src/wombmodels/artifacts.py`):** expanded scrubbed isolated-subprocess exact-byte reproduction across all 8 core single-config D12 twin, acquisition-spec, reciprocal, sensor-failover, common-cause, multi-unit contention, and transition-demand bundle kinds (`T21`, `T23`, `T24`, `T27–T31`), increasing supported exact-byte rerun coverage from **6 → 14** bundle kinds while preserving every M5 `simulate/1` and `identifiability/1` contract, `0/1/2` exit code, and `config/program/roadmap.json` evidence SHA-256 pin.
- **Deterministic 90-day audit-readiness rollup (`wombmodels audit-inventory`, `src/wombmodels/inventory_audit.py`, bundle kind `evidence_inventory_audit`):** validates all `107` tracked evidence files (`34` observation cards / `1,714` observations, `37` source-inventory JSON manifests + `25` CSVs indexing `114` unique DOIs and `33` PMCIDs with zero falsely promoted candidates, `4` perfusion manifests + `5` CSVs, `config/evidence.json` with `5/5` human transition edges `not_reported`, and read-only `EVIDENCE.md` Markdown table hygiene catching orphaned rows `71–72`) with zero dependency on untracked `artifacts/`.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,118 tests passed** (`279.409s`, 0 skips in the local-evidence-equipped working tree).
- `python3 -B scripts/clean_checkout_tests.py`: **1,118 tests** (`108.279s`), **223 expected `@requires_local_evidence` skips**, **895 non-skipped tests**, and no failures.
- `.github/workflows/tests.yml` was extended additively for `audit-inventory` strict verification and T21/T24 fresh + relocated `rerun-bundle` exact-byte `cmp` checks; the exact shell pipeline passed locally (`CI_WAVE4_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Canonical `audit-inventory` bundle (`artifacts/inventory-audit-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs); `inventory_audit_report.json` SHA-256 `2422e5a8e1458dc1a6805cf45b08305a1e41cc905682ee1b0e35a40dcad53773`.

Established: local software determinism, exact-byte offline rerun parity across 14 bundle kinds, arithmetic source-cell auditing, and tracked evidence-corpus schema verification only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.**

## Update — Wave 5: Castaldi 2025 EXTEND audit, 24-kind `rerun-bundle` parity & 10-kind `visualize-twin` coverage (2026-12-06, agent-run)

Honoring Decision **D24** (zero new dimensionless physics models; no synthetic task `T36`), Wave 5 closed the remaining primary-source audit and offline reproduction/visualization parity items as the natural D24 software completion milestone awaiting human review:

- **Castaldi et al. (2025) CHOP EXTEND audit & 2025 OA perfusion screen (`CASTALDI_2025_EXTEND_CORD_TRACTION_AUDIT_2026-12-06.md`):** offline SHA-256-pinned forensic extractor `audit-castaldi-source` (`src/wombmodels/castaldi_source.py`, `tests/test_castaldi_source.py`, 8 tests) for Castaldi, Davey, Flake et al. (*Frontiers in Medicine*, 2025-11-04, `PMC12696492`, `CC BY 4.0`, XML retained locally only — extracting all 56 literal Table 1 cells across `N = 3` fetal lambs / 29 umbilical cord traction trials, generating 16 validated observations, 8 `before_after` pairs, and 1 `cohort_coverage` block, and flagging `N = 3` lamb pseudoreplication, asymmetric `[min–max]`-scale intervals mislabeled `"95% CI"`, ANS-mature `MACP` 2× `t`-test `p = 0.007` vs ANOVA `p = 0.014` mismatch + `FHR` `t²` vs ANOVA divergence, and ANOVA `(t)` subheader typo), plus metadata-only inventory `config/source_inventories/ex_vivo_perfusion_2025_oa_screen.json` (Bryant et al. 2025 `PMC12817888`; Schoenmakers et al. 2025 `PMC12304831`).
- **24-kind standalone `rerun-bundle` parity (`src/wombmodels/reproduction.py`, `src/wombmodels/artifacts.py`, `tests/test_reproduction_theory_and_early_d12.py`):** expanded scrubbed isolated-subprocess exact-byte reproduction across the 10 remaining non-habitat standalone single-JSON-config bundle kinds (7 theory/verification kinds: `transport-model`, `mechanics-model`, `verify-transport`, `verify-mechanics`, `verify-transport-matrix`, `transport-identifiability`, `collection-accounting`; 3 early D12 kinds: `growth-scaling-model`, `spatial-delivery-model`, `growth-mechanics-model`), bringing exact-byte rerun coverage from **14 → 24** bundle kinds while keeping all 4 `habitat-*` pinned `reproduction_plan.json` SHA-256 hashes, all M5 `simulate/1` and `identifiability/1` contracts, `0/1/2` exit codes, and `config/program/roadmap.json` pins unchanged.
- **10-kind offline 3D `visualize-twin` parity (`src/wombmodels/visualizations.py`, `tests/test_visualizations_fault_and_station.py`):** extended the standalone offline HTML/SVG 3D viewer from **6 → 10** twin families by adding `T28` (`dimensionless_sensor_failover`, 6 traces), `T29` (`dimensionless_common_cause_fault`, 9 traces), `T31` (`dimensionless_transition_demand`, 12 traces), and `T32` (`dimensionless_station_observability`, 6 `unit_b_local_*` traces) with strict `True`/`False` flag parsing and `unit` label checks, while keeping all 6 previously supported twin families byte-identical.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,133 tests passed** (`383.250s`, 0 skips in the local-evidence-equipped working tree).
- `python3 -B scripts/clean_checkout_tests.py`: **1,133 tests** (`141.073s`), **227 expected `@requires_local_evidence` skips**, **906 non-skipped tests**, and no failures.
- `.github/workflows/tests.yml` was extended additively for T19 (`growth-scaling-model`) and `verify-transport` fresh/relocated `rerun-bundle` exact-byte `cmp` checks plus T29 and T32 `visualize-twin` strict verification; the exact shell pipeline passed locally (`CI_WAVE5_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Wave 5 `audit-inventory` rollup (`artifacts/inventory-audit-wave5-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs), validating **109** tracked evidence files (`34` observation cards / `1,714` observations, `39` source-inventory JSONs + `25` CSVs indexing `117` unique DOIs and `36` PMCIDs, `4` perfusion manifests + `5` CSVs, `config/evidence.json` with `5/5` human transitions `not_reported`, and `EVIDENCE.md` untouched with orphaned rows `71–72` reported read-only); `inventory_audit_report.json` SHA-256 `06f0462c85a401db165d94de6632b03471cd067ba3d99cf3316fe05b5ae2e1e4`.

Established: local software determinism, exact-byte offline rerun parity across 24 standalone bundle kinds, offline 3D visualization across 10 twin families, arithmetic source-cell auditing, and tracked evidence-corpus schema verification only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.**

## Update — Wave 6: 2025 human perfusion forensic audits & 6-study matrix, 30-kind `rerun-bundle` parity (17/17 D12) & 11-family `visualize-twin` coverage (2026-12-06, agent-run)

Honoring Decision **D24** (zero new dimensionless physics models; no synthetic task `T36`), Wave 6 completed forensic extraction of the two 2025 OA human ex-vivo placental perfusion cohorts screened in Wave 5, synthesized the six-study human perfusion comparability matrix, and closed the remaining non-habitat `rerun-bundle` and D12 `visualize-twin` parity gaps:

- **2025 OA human ex-vivo placental perfusion forensic audits & 6-study comparability matrix (`PERFUSION_2025_FORENSIC_AUDITS_AND_MATRIX_2026-12-06.md`):** offline SHA-256-pinned forensic extractors `audit-schoenmakers-source` (`src/wombmodels/schoenmakers_source.py`, `tests/test_schoenmakers_source.py`, 8 tests; `PMC12304831`, `CC BY-NC 4.0`, 354 tbody cells across Tables 1–3, 16 Table 3 observations, 2 complete `cohort_coverage` blocks — exposing a hard double Table 1 BMI contradiction where `6 + 2 = 8 ≠ 9`, `2 + 1 = 3 ≠ 2`, and early-onset PE continuous BMI max `35.3 kg/m²` contradicts printed `1 (20%)` in `≥40 kg/m²`, alongside 40% perfusion attrition, 3/3 normotensive term male control confounding, and Placenta `#8` `"missing"` disc weight) and `audit-bryant-source` (`src/wombmodels/bryant_source.py`, `tests/test_bryant_source.py`, 8 tests; `PMC12817888`, `CC BY-NC-ND 4.0`, 198 tbody cells across Tables 1–3, 75 `mean_sd` observations across `Pre-exp..240 min`, 1 complete `31→28+3` `cohort_coverage` block — exposing the `31 → 28 → 9–10 → 8–10` denominator cascade, triple AAG `n` contradiction across Methods / Data analysis / Results, swapped Table 2 footnotes `b`/`c`, pasted Fig. 5 caption, `"15.2% ± 5 μg/g tissue"` unit error, significant 4h untreated Control viability decline with a `14.2 pp` β-hCG ratio-of-means vs mean-of-ratios divergence, and `30–36%` tissue sequestration), plus a six-study human ex-vivo perfusion comparability matrix (Mathiesen 2020, Eliesen 2024, Schoenmakers 2025, Bryant 2025, Ollivier 2026, Loza 2026; `6/6` DOIs verified cleanly via `refcheck.py --all`) and two candidate inventories (`schoenmakers_2025_betamethasone_perfusion.json`, `bryant_2025_pritelivir_perfusion.json`). All raw XMLs remain strictly in gitignored `artifacts/`.
- **30-kind standalone `rerun-bundle` parity (`src/wombmodels/artifacts.py`, `src/wombmodels/schematics.py`, `src/wombmodels/reproduction.py`, `tests/test_reproduction_remaining_bundles.py`):** expanded scrubbed isolated-subprocess exact-byte reproduction from **24 → 30** self-contained bundle kinds by adding `dimensionless_platform_requirements` (`T25`, `platform-requirements-model/1`, completing **17/17 D12 `T19–T35`** exact-byte rerun coverage without touching pinned `platform_requirements.py`), `synthetic_exchange_design_sweep` (`design-sweep/1`), `reviewed_evidence_map` (`evidence-report/1`), `developmental_observation_intake` (`validate-observations/1`, standalone `not_requested` guard rejecting `--source-root` runs), `specimen_phenotype_intake` (`validate-phenotypes/1`, standalone `not_requested` guard rejecting `--source-root` runs), and `machine_schematic` (`schematics/1`), while keeping all 4 `habitat-*` pinned `reproduction_plan.json` SHA-256 hashes, all M5 `simulate/1` and `identifiability/1` contracts, `0/1/2` exit codes, and `config/program/roadmap.json` pins unchanged.
- **11-family offline 3D `visualize-twin` parity (`src/wombmodels/visualizations.py`, `tests/test_visualizations_contention.py`):** extended the standalone offline HTML/SVG 3D viewer from **10 → 11** twin families (completing **11/11** D12 trajectory twin families: `T21, T23, T27–T35`) by adding `T30` (`dimensionless_multi_unit_contention`, 24 traces, `CONTENTION_AXES = ("local_stock", "shared_reservoir")`, conditional `EXTENDED_COLORS` palette for `> 12` series, compact 4-column SVG legend, zero edits to pinned `multi_unit_contention.py`), while keeping all 10 previously supported twin families byte-identical.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,157 tests passed** (`486.475s`, 0 skips in the local-evidence-equipped working tree).
- `python3 -B scripts/clean_checkout_tests.py`: **1,157 tests** (`164.498s`), **235 expected `@requires_local_evidence` skips**, **922 non-skipped tests**, and no failures.
- `.github/workflows/tests.yml` was extended additively for T25 (`platform-requirements-model`), `evidence-report`, and `validate-observations` fresh/relocated `rerun-bundle` exact-byte `cmp` checks plus T30 (`multi-unit-contention-model`) `visualize-twin` strict verification; the exact shell pipeline passed locally (`CI_WAVE6_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Wave 6 `audit-inventory` rollup (`artifacts/inventory-audit-wave6-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs), validating **111** tracked evidence files (`34` observation cards / `1,714` observations, `41` source-inventory JSONs + `25` CSVs indexing `117` unique DOIs and `36` PMCIDs, `4` perfusion manifests + `5` CSVs, `config/evidence.json` with `5/5` human transitions `not_reported`, and `EVIDENCE.md` untouched with orphaned rows `71–72` reported read-only); `inventory_audit_report.json` SHA-256 `3e0b92ae998616230b486555e365f7d404212659833bc64c57912881339e7d20`.

Established: local software determinism, exact-byte offline rerun parity across 30 standalone bundle kinds (including 17/17 D12 tasks), offline 3D visualization across all 11 D12 trajectory twin families, arithmetic source-cell auditing, and tracked evidence-corpus schema verification only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.**

## Update — Wave 7: 2026 human fetal-placental vascular forensic audits, 32-kind standalone `rerun-bundle` completion & `audit-inventory` v2 governance checks (2026-12-06, agent-run)

Honoring Decision **D24** (zero new dimensionless physics models; no synthetic task `T36`), Wave 7 audited two 2026 `CC BY 4.0` human *in-vivo* fetal vascular/MRI cohorts grounding **T35**, completed exact-byte `rerun-bundle` parity across 100% of unpinned standalone bundle kinds, and upgraded `audit-inventory` with cross-repository governance checks (catching and repairing a pre-existing `.gitattributes` clean-checkout CRLF pin drift):

- **2026 human *in-vivo* fetal-placental vascular & MRI forensic audits (`HUMAN_FETAL_PLACENTAL_VASCULAR_AUDITS_2026-12-06.md`):** offline SHA-256-pinned forensic extractors `audit-baldauf-source` (`src/wombmodels/baldauf_source.py`, `tests/test_baldauf_source.py`, 8 tests; Baldauf et al. 2026, *Pediatric Research*, `10.1038/s41390-025-04698-3`, `PMC13672080`, `CC BY 4.0`, 282 tbody cells across Tables 1–3, 24 validated observations, 1 complete `121→76+45` `cohort_coverage` block — exposing **15/33 missing-decimal Table 3 negative betas** [`100×–1,000×` corruption into impossible `-1.01 L` to `-2.88 L` fetal brain losses], Discussion-vs-Results interaction sign inversion, `100%` single-site/scanner control confounding [`CHLA 55/76 vs 0/45`, `UPMC 21/76 vs 45/45`], `67%` clinically-referred control pathology bias, exact MVM/FVM overlap `14+15-28=1`, `8/8` weighted-mean reconciliations, and editorial defects) and `audit-canga-source` (`src/wombmodels/canga_source.py`, `tests/test_canga_source.py`, 8 tests; Çanga et al. 2026, *Diagnostics*, `10.3390/diagnostics16142253`, `PMC13409101`, `CC BY 4.0`, 334 tbody cells across Tables 1–5, 38 validated observations, 1 complete `112→80+32` LO-FGR `cohort_coverage` block — exposing the Table 3 `Non-CAPO` BMI `Q3 = 39.43` outlier anomaly, Table 5 `1:1` case-control base-rate margin fallacy, `3` binary `Mann–Whitney U` footnote mismatches, missing header `n = 80`, `+1.6 wk` GA-at-scan confounding, unblinded sonographer ascertainment, exact `EFW` weighted-mean/crude-OR verification, and human *in-vivo* T35 boundary-blindness evidence), plus two candidate inventories (`baldauf_2026_placenta_fetal_brain_mri.json`, `canga_2026_umbilical_portal_fgr.json`) and a 4-study T35 vascular synthesis (`4/4` DOIs verified cleanly via `refcheck.py --all --scan`). All raw XMLs remain strictly in gitignored `artifacts/`.
- **32-kind standalone `rerun-bundle` completion (`src/wombmodels/artifacts.py`, `src/wombmodels/reproduction.py`, `tests/test_reproduction_settlement_and_occupancy.py`):** expanded scrubbed isolated-subprocess exact-byte reproduction from **30 → 32** self-contained bundle kinds by adding the final two unpinned standalone kinds — `dimensionless_settlement_perfusion_bridge` (`settlement-contribution/1`) and `dimensionless_habitat_occupancy_rollup` (`habitat-occupancy-rollup/1`, supporting conditional optional metadata keys) — completing **100% of unpinned standalone bundles** while leaving all 3 `PINNED_EXISTING_OUTPUTS` habitat kinds (`habitat_interface`, `habitat_stress`, `habitat_duty_sweep`), all M5 contracts, `0/1/2` exit codes, and `config/program/roadmap.json` pins untouched.
- **`audit-inventory` v2 governance & clean-checkout `.gitattributes` fix (`src/wombmodels/inventory_audit.py`, `.gitattributes`, `tests/test_inventory_audit.py`):** added read-only `DOCUMENT_MAP.md` completeness checks, tracked `config/program/roadmap.json` SHA-256 pin verification (`89/89` matched; explicitly skipping `9` untracked `artifacts/` pins so `artifacts_directory_consulted` stays strictly `False`), fail-closed biological/clinical gate non-advancement enforcement (`biological_gates_advanced: 0`), and cross-surface DOI/PMCID counts (`126` DOIs, `38` PMCIDs across observations + inventories + perfusion). Running the upgraded check in `scripts/clean_checkout_tests.py` immediately caught that `COMPUTE_CALIBRATION_T07_MEASUREMENTS_2026-10-11.json` (pinned in `A08`/`T07`) was missing `-text` in `.gitattributes`, causing CRLF→LF pin drift on clean checkout; adding it to `.gitattributes` restored `89/89` tracked-pin parity on clean checkout.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,181 tests passed** (`357.252s`, 0 skips in the local-evidence-equipped working tree).
- `python3 -B scripts/clean_checkout_tests.py`: **1,181 tests** (`117.451s`), **243 expected `@requires_local_evidence` skips**, **938 non-skipped tests**, and no failures.
- `.github/workflows/tests.yml` was extended additively for `settlement-contribution` and `habitat-occupancy-rollup` fresh/relocated `rerun-bundle` exact-byte `cmp` checks plus `audit-inventory` v2 governance assertions; the exact shell pipeline passed locally (`CI_WAVE7_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Wave 7 `audit-inventory` rollup (`artifacts/inventory-audit-wave7-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs), validating **115** tracked files (`34` observation cards / `1,714` observations, `43` source-inventory JSONs + `25` CSVs indexing `119` unique DOIs and `38` PMCIDs [`126` DOIs / `38` PMCIDs across all tracked surfaces], `4` perfusion manifests + `5` CSVs, `config/evidence.json` with `5/5` human transitions `not_reported`, `EVIDENCE.md` untouched with orphaned rows `71–72` reported read-only, `DOCUMENT_MAP.md` clean across `97` root docs, and `89/89` tracked `roadmap.json` pins matching with `0` biological/clinical gates advanced); `inventory_audit_report.json` SHA-256 `c69aeadfb1d86d3898a396fb76e04477bcf48bd862814eb1e706dba60f491454`.

Established: local software determinism, exact-byte offline rerun parity across all 32 unpinned standalone bundle kinds (including 17/17 D12 tasks), offline 3D visualization across all 11 D12 trajectory twin families, arithmetic source-cell auditing, and tracked evidence/governance schema & pin verification only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.**

## Update — Wave 8: G3/G4/G5 umbilical-cannulation & periviable baseline audits, 14-family `visualize-twin` (100% D12 trajectory) & `schemas/*.json` parity governance (2026-12-06, agent-run)

Honoring Decision **D24** (zero new dimensionless physics models; no synthetic task `T36`), Wave 8 added two `CC BY 4.0` primary-source forensic audits bridging **G3** artificial-placenta umbilical cannulation and **G4/G5** `22–23 wk` periviable human clinical baselines, completed `14/14` (`100%`) D12 trajectory coverage in `visualize-twin`, and added stdlib Draft 2020-12 schema contract & enum parity governance:

- **G3 AP umbilical-cannulation & G4/G5 periviable human forensic audits (`AP_CANNULATION_AND_PERIVIABLE_BASELINE_AUDITS_2026-12-06.md`):** offline SHA-256-pinned forensic extractors `audit-hoyos-banchon-source` (`src/wombmodels/hoyos_banchon_source.py`, `tests/test_hoyos_banchon_source.py`, 8 tests; Hoyos Banchon et al. 2025, *Front Bioeng Biotechnol*, `10.3389/fbioe.2025.1663442`, `PMC12583208`, `CC BY 4.0`, 120 Table 1 tbody cells across 15 term cords, 57 individual-cord observations, 14 `interface_sides` pairs, 2 complete `cohort_coverage` blocks [`67→15+52`, `15→5+5+5`] — verifying `14/14` exact `ΔpV + ΔpA == ΔpTotal` additivity [`52–211 mmHg`, mean `116.5`; `VAA` `-56.8%` arterial drop vs `VA`], severe `67→15→5` [`7.5%`] all-start attrition, Cord `#11` failed pressure literal `('--', '--', '')`, off-7th GA decimals on Cords `#8`/`#15`, Results `2.5–9.4 min` vs Discussion `2.45 min` cannulation discrepancy, and `~6.2×` term-to-periviable weight gap [`3,343.3 g` vs `536 g`]) and `audit-naseh-source` (`src/wombmodels/naseh_source.py`, `tests/test_naseh_source.py`, 8 tests; Naseh et al. 2026, *Pediatr Res*, `10.1038/s41390-025-04186-8`, `PMC13221281`, `CC BY 4.0`, 155 literal cells across Tables 1–4, 25 group-summary observations, 1 complete `80→75+5` `cohort_coverage` block — exposing 7 forensic catches: Table 2 `Survived` `31 + 5 = 36 ≠ 39` vs `Surviving infants (n = 39)`, Table 2 BPD grade 3 `'4 (5)'` denominator impossibility [`4/75 = 5.3%`], Table 4 `'NA*'` contradiction vs Table 2's 4 cases, Table 1 surgical NEC `'11 (16)'` undisclosed denominator, Table 2 `Apgar <4` `'15 (24)'` truncation & `15 + 2 = 17 ≠ 19`, misplaced Table 1 `<thead>` row + binary `^Mann-Whitney U-test` + `Correct+High` pooling + omitted Table 3 `n`/`'5.5 (5.5)'`, and `63/70` [`90%`] initial UVC malposition + exact birth-weight reconciliation [`535.96` vs `536 ± 92 g`]), plus two candidate inventories (`hoyos_banchon_2025_umbilical_ecmo.json`, `naseh_2026_periviable_22_23wk_access.json`) and a 5-study G3 ↔ G4/G5 synthesis. All raw XMLs remain strictly in gitignored `artifacts/`.
- **14-family offline 3D `visualize-twin` completion (`src/wombmodels/visualizations.py`, `tests/test_visualizations_early_d12.py`):** extended the standalone offline HTML/SVG 3D viewer from **11 → 14** twin families (**100%** of D12 trajectory models: `T19–T23`, `T27–T35`) by adding `T19` (`dimensionless_growth_scaling_theory`, mapping `tissue_stock_configured`/`tissue_stock_witness` to `configured`/`witness` traces), `T20` (`dimensionless_spatial_delivery_theory`), and `T22` (`dimensionless_growth_mechanics_theory`, 3 traces `paced`, `fixed_stiffness`, `damage_witness`) while keeping all 11 previously supported twin families byte-identical.
- **JSON Schema Draft 2020-12 contract parity & `audit-inventory` schema governance (`tests/test_schema_parity.py`, `src/wombmodels/inventory_audit.py`, `tests/test_inventory_audit.py`):** added a deterministic stdlib-only Draft 2020-12 shape validator and 1:1 runtime enum parity suite across all 4 committed schemas (`schemas/*.json`), validating all 34 tracked observation cards (`config/observations/*.json`) and both intake fixtures plus negative drift/violation checks; extended `audit-inventory` with `_audit_schemas` checking all `4` schemas and `39` enum surfaces (`clean = true`, `enum_mismatches = []`) without consulting `artifacts/` or modifying `schemas/` or `EVIDENCE.md`.

Fresh Python 3.12.3 validation (with bytecode disabled and `ResourceWarning` treated as an error):

- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest discover -s tests`: **1,207 tests passed** (`471.831s`, 0 skips in the local-evidence-equipped working tree).
- `PYTHONPATH=src python3 -B -W error::ResourceWarning -m unittest tests/test_readme_commands.py tests/test_document_map.py tests/test_inventory_audit.py -v`: **16 tests passed** (`22.606s`).
- Clean-checkout validation (`python3 -B scripts/clean_checkout_tests.py`, expecting **1,207 tests** with **251 expected `@requires_local_evidence` skips** [`243` Wave 7 baseline + `4` in `test_hoyos_banchon_source.py` + `4` in `test_naseh_source.py`] and **956 non-skipped tests**): scheduled post-commit against the final Wave 8 clean tree.
- `.github/workflows/tests.yml` was extended additively for `T19` (`growth-scaling-model`), `T20` (`spatial-delivery-model`), and `T22` (`growth-mechanics-model`) `visualize-twin` + `verify-bundle --strict` checks and `audit-inventory` `schemas` governance assertions; the exact Wave 8 CI shell pipeline passed locally (`CI_WAVE8_SMOKE_OK`). **GitHub Actions was not run**; local execution does not establish remote CI success.
- Canonical Wave 8 `audit-inventory` rollup (`artifacts/inventory-audit-wave8-2026-12-06/`): `verify-bundle --strict` passed (`bytes_verified: true`, 6/6 outputs), validating **121** tracked files (`34` observation cards / `1,714` observations, `45` source-inventory JSONs [`40` explicit candidate/pending, `5` legacy cycle manifests] + `25` CSVs indexing `121` unique DOIs and `40` PMCIDs [`128` DOIs / `40` PMCIDs across all tracked surfaces], `4` perfusion manifests + `5` CSVs, `config/evidence.json` with `5/5` human transitions `not_reported`, `EVIDENCE.md` untouched with orphaned rows `71–72` reported read-only, `DOCUMENT_MAP.md` clean across `98` root docs, `89/89` tracked `roadmap.json` pins matching with `0` biological/clinical gates advanced, and `4/4` `schemas/*.json` / `39` enum surfaces matching runtime constants with `0` mismatches); `inventory_audit_report.json` SHA-256 `5dc7c372022536b869c4b3b916285c3f5fb060f331f15a9d75f7a4db43442707`.

Established: local software determinism, exact-byte offline rerun parity across all 32 unpinned standalone bundle kinds (including 17/17 D12 tasks), offline 3D visualization across all 14 D12 trajectory twin families (`100%`), stdlib Draft 2020-12 schema & runtime enum parity across all 4 schemas and 34 tracked observation cards, arithmetic source-cell auditing, and tracked evidence/governance pin verification only. **No biological validation, physiological calibration, clinical readiness, hardware quotation, procurement authorization, or human gestation prediction is established, and no biological or clinical gate (`G1`–`G8`) has moved.** (AI-assisted software and literature-audit records using Python standard library only; credits retained to all cited authors and data depositors.)
