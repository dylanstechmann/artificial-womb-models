# Held-Out Fault Detector Benchmark Qualification (Wave 13A, 2026-12-08)

**Status:** AI-assisted software qualification record for a personal hobby and learning project; not independently reviewed, not physiological data, and not a hardware alarm specification.  
**Scope & provenance:** Companion benchmark to pinned T29 [COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md](COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md) (which remains untouched to preserve its roadmap SHA-256 pin). Ports the held-out onset-schedule and threshold-calibration benchmark originally authored by OpenAI Codex on PR #2 (`83856bd`) and hardened with PR #3's (`72f02c3`) actuator-offset regression assertion into `main`, with two Wave 13A clean-integration adaptations:
1. A module-local `_integration_rate(...)` helper in `src/wombmodels/fault_benchmark.py` so pinned `src/wombmodels/common_cause_fault.py` stays byte-identical (`0` edits).
2. A deterministic `benchmark_plan.json` input manifest emitted alongside `source_config.json`, enabling scrubbed-subprocess exact-byte reproduction via `wombmodels rerun-bundle` (`entry_point: benchmark-fault-detectors/1`) across default, `--calibrate-thresholds`, and `--compare-actuator-thresholds` bundles without staging output reports as inputs.

**Capability boundary:** Every rate, threshold, noise standard deviation, time interval, and fault magnitude in `examples/common_cause_fault_fixture.json` is an invented dimensionless software quantity. Passing software checks and exact-byte reruns establish deterministic code behavior only — never sensor reliability, alarm certification, biological measurements, physiological calibration, or clinical safety.

---

## 1. Benchmark Design & Scoring Contract

The CLI command `wombmodels benchmark-fault-detectors` evaluates the frozen T29 `disagreement_freeze` and `balance_augmented_freeze` detectors on the `synthetic` variant across three coupled noise multipliers (`1×`, `2×`, `4×`, scaling both `monitor.noise_sd` and `fault_experiment.actuator_noise_sd` together):

- **Held-out onset schedules:** Each configured fault template keeps its magnitude and duration while its onset is shuffled without replacement across eligible output-grid starts (excluding `t = 0`, any shortened terminal step, and all starts present in the source fixture).
- **Disjoint noise streams:** Each replicate reserves four deterministic random streams (`seed`, `seed + 1`, `seed + 2`, `seed + 3`), disjoint from the fixture's own streams and disjoint across fixed-threshold (`replicates ≤ 32`), calibration controls (`12` no-fault controls per noise level and detector), shared-calibration evaluation, and separate-actuator-comparison evaluation blocks.
- **Paired first-alarm scoring:** Each injected event is simulated independently alongside a noise-matched no-fault control. A credited `detected` outcome requires the first fault confirmation to fall within `[start, end]` inclusive and strictly before any confirmation in the paired control (`first_alarm < control_first_alarm` if the control alarms). Pre-fault, coincident-control, late, and absent alarms all count as missed; median detection delay is computed over credited detections only.

---

## 2. Verified Software Results on `examples/common_cause_fault_fixture.json`

All tables below were verified directly on 2026-12-08 against `src/wombmodels/fault_benchmark.py` with strict bundle verification (`bytes_verified = true`).

### 2.1 Fixed-threshold held-out benchmark (`--replicates 12`, `288` runs)

```sh
PYTHONPATH=src python3 -B -m wombmodels benchmark-fault-detectors --config examples/common_cause_fault_fixture.json --replicates 12 --out artifacts/fault-benchmark-default
PYTHONPATH=src python3 -B -m wombmodels verify-bundle --strict --bundle artifacts/fault-benchmark-default
PYTHONPATH=src python3 -B -m wombmodels rerun-bundle --bundle artifacts/fault-benchmark-default --out artifacts/fault-benchmark-default-rerun
```

| Simulated noise | Detector | Detected / events | Missed | False alarms / controls | Median delay |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1× | `disagreement_freeze` | 12 / 36 | 24 | 0 / 12 | 0.5 |
| 1× | `balance_augmented_freeze` | 36 / 36 | 0 | 0 / 12 | 0.5 |
| 2× | `disagreement_freeze` | 11 / 36 | 25 | 2 / 12 | 0.5 |
| 2× | `balance_augmented_freeze` | 33 / 36 | 3 | 2 / 12 | 0.5 |
| 4× | `disagreement_freeze` | 2 / 36 | 34 | 12 / 12 | 0.5 |
| 4× | `balance_augmented_freeze` | 2 / 36 | 34 | 12 / 12 | 0.5 |

At `1×` noise, `disagreement_freeze` detects only the `12/12` primary-only biases, whereas `balance_augmented_freeze` detects all `36/36` events (primary bias, common-sensor bias, and actuator offset). At `4×` noise with unscaled `1×` thresholds, both detectors raise premature false alarms in all `12/12` controls, collapsing credited detections to `2/36`.

### 2.2 Shared control-calibrated thresholds (`--replicates 12 --calibrate-thresholds`, `792` runs: `216` calibration + `576` evaluation)

Candidate shared threshold multipliers `{1, 2, 4}` are evaluated on `12` separate no-fault calibration controls per detector and noise level; the smallest quiet multiplier advances (keeping the 2-sample confirmation count fixed).

```sh
PYTHONPATH=src python3 -B -m wombmodels benchmark-fault-detectors --config examples/common_cause_fault_fixture.json --replicates 12 --calibrate-thresholds --out artifacts/fault-benchmark-calibrated
PYTHONPATH=src python3 -B -m wombmodels verify-bundle --strict --bundle artifacts/fault-benchmark-calibrated
PYTHONPATH=src python3 -B -m wombmodels rerun-bundle --bundle artifacts/fault-benchmark-calibrated --out artifacts/fault-benchmark-calibrated-rerun
```

| Simulated noise | Selected shared multiplier (both detectors) | `disagreement_freeze` detections (fixed → calibrated) | `balance_augmented_freeze` detections (fixed → calibrated) | False-alarm controls (fixed → calibrated, each detector) |
| ---: | ---: | ---: | ---: | ---: |
| 1× | 1× | 12 / 36 → 12 / 36 | 36 / 36 → 36 / 36 | 0 / 12 → 0 / 12 |
| 2× | 2× | 12 / 36 → 12 / 36 | 36 / 36 → 36 / 36 | 0 / 12 → 0 / 12 |
| 4× | 4× | 2 / 36 → 11 / 36 | 5 / 36 → 25 / 36 | 12 / 12 → 0 / 12 |

At `4×` noise, shared `4×` scaling eliminates control false alarms (`12/12 → 0/12`), but raises `actuator_threshold` to `0.40` above the `0.35` injected actuator offset, so `balance_augmented_freeze` misses `11/12` actuator offsets (`25/36` total detections).

### 2.3 Separate actuator threshold comparison (`--replicates 32 --compare-actuator-thresholds`, `984` runs: `216` calibration + `768` evaluation)

Holding the fitted sensor thresholds (`disagreement_threshold`, `balance_threshold`) at the shared calibration fit and fitting `actuator_threshold` separately over `{1, 2, 4}` on the same `12` calibration controls (scored on the complete `balance_augmented_freeze` detector) is evaluated on `32` fresh paired seeds:

```sh
PYTHONPATH=src python3 -B -m wombmodels benchmark-fault-detectors --config examples/common_cause_fault_fixture.json --replicates 32 --compare-actuator-thresholds --out artifacts/fault-benchmark-actuator
PYTHONPATH=src python3 -B -m wombmodels verify-bundle --strict --bundle artifacts/fault-benchmark-actuator
PYTHONPATH=src python3 -B -m wombmodels rerun-bundle --bundle artifacts/fault-benchmark-actuator --out artifacts/fault-benchmark-actuator-rerun
```

| Simulated noise | Sensor multiplier | Actuator multiplier (shared → separate) | Actuator offsets caught | All faults caught | Controls with an alarm |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1× | 1× | 1× → 1× | 32 / 32 → 32 / 32 | 96 / 96 → 96 / 96 | 0 / 32 → 0 / 32 |
| 2× | 2× | 2× → 1× | 32 / 32 → 32 / 32 | 96 / 96 → 96 / 96 | 0 / 32 → 0 / 32 |
| 4× | 4× | 4× → 1× | 5 / 32 → 32 / 32 | 68 / 96 → 94 / 96 | 0 / 32 → 1 / 32 |

At `4×` noise, matched-pair outcomes show `+27` actuator-offset detections gained exclusively by the separate actuator fit (`5` both, `27` separate-only, `0` shared-only), `32/32` primary biases caught by both, `1` common-sensor-bias loss (`30` both, `1` shared-only, `1` neither) due to a coincident control alarm, and `1/32` no-fault control false alarm (`0` both, `1` separate-only).

---

## 3. Published Bundle Inventory & Standalone Rerun Contract

Bundle kind: `dimensionless_fault_detector_benchmark` (registered in `KNOWN_BUNDLE_KINDS`, `DIMENSIONLESS_BUNDLE_KINDS`, and `RERUN_ENTRY_POINTS` as `benchmark-fault-detectors/1`).

- **Declared rerun inputs:** `source_config.json` (`-> config.json`) and `benchmark_plan.json` (`-> benchmark_plan.json`, containing `schema_version: 1`, `replicates`, `calibrate_thresholds`, and `compare_actuator_thresholds`).
- **Published files:** `source_config.json`, `benchmark_plan.json`, `benchmark_runs.csv`, `benchmark_report.json`, `REPORT.md`, `reproduction_plan.json`, `receipt.json`, plus conditional `calibration_runs.csv` whenever `calibrate_thresholds` or `compare_actuator_thresholds` is enabled.
- **Preflight tamper guards:** `rerun-bundle` cross-validates `benchmark_plan.json` against `receipt["metadata"]`, rejects boolean-false optional flags or mutually exclusive flag combinations, and enforces exact conditional presence/absence of `calibration_runs.csv` before spawning the isolated `python -I -B` runner.

## 4. Explicit Limits

1. All quantities are synthetic dimensionless numbers from T29; calibration assumes the simulated noise multiplier is known a priori and reflects only this specific fixture, noise law, and `confirmation_samples = 2` rule.
2. Exact-byte `rerun-bundle` checks prove deterministic software reproduction on the recorded implementation only, not empirical alarm reliability or physical safety.
3. No biological, clinical, or regulatory gate (`G1`–`G8`) advances.
