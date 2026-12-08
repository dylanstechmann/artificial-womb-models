# Dimensionless Alarm Confirmation & AR(1) Persistence Benchmark Qualification (Wave 14B, 2026-12-08)

**Status:** AI-assisted software qualification record for a personal hobby and learning project; not independently reviewed, not physiological data, and not a hardware alarm specification.  
**Scope & provenance:** Companion benchmark to pinned T29 [COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md](COMMON_CAUSE_FAULT_QUALIFICATION_2026-11-12.md) and Wave 13A [FAULT_DETECTOR_BENCHMARK_QUALIFICATION_2026-12-08.md](FAULT_DETECTOR_BENCHMARK_QUALIFICATION_2026-12-08.md) (both `src/wombmodels/common_cause_fault.py` and `src/wombmodels/fault_benchmark.py` remain completely untouched). Ports the alarm-confirmation and correlated-meter-persistence stress study originally authored by OpenAI Codex on closed PR #3 (`25d33dd`) into a self-contained, strictly dimensionless standard-library CLI module (`src/wombmodels/alarm_persistence.py`) with two clean-integration adaptations:

1. **Zero archived `.zip` inputs:** Recomputes the `4x`-noise `separate_actuator` threshold multipliers directly in-memory via `fault_benchmark._fit_policies` on the supplied `examples/common_cause_fault_fixture.json` (`12` disjoint no-fault calibration controls starting at seed `20261149`), reproducing `sensor_threshold_multiplier = 4` (`0.48`) and `actuator_threshold_multiplier = 1` (`0.10`) without any archived bundle dependency.
2. **Standalone `rerun-bundle` exact-byte parity:** Emits `persistence_plan.json` (`{"schema_version": 1, "replicates": replicates}`) alongside `source_config.json`, registered under `RERUN_ENTRY_POINTS["dimensionless_alarm_persistence_benchmark"] = "benchmark-alarm-persistence/1"` with preflight metadata/plan cross-validation and scrubbed-subprocess reproduction.

**Capability boundary:** Every rate, threshold, offset duration, noise standard deviation, and AR(1) lag-one correlation in `examples/common_cause_fault_fixture.json` and `src/wombmodels/alarm_persistence.py` is an invented dimensionless software quantity (measured strictly in `dimensionless_time`, dimensionless units, and samples — zero physical time or pressure units). Passing strict verification and exact-byte reruns establishes deterministic software behavior only — never sensor reliability, alarm certification, biological measurements, physiological calibration, or clinical safety.

---

## 1. Benchmark Design & Scoring Contract

The CLI command `wombmodels benchmark-alarm-persistence` evaluates three confirmation rules at `4x` simulated noise (`sensor_noise_sd = 0.08`, `actuator_noise_sd = 0.04` in dimensionless units) on the `synthetic` variant:

- **`current`:** confirms after `2` consecutive samples where any residual (disagreement, balance, or actuator) exceeds its threshold.
- **`separate_two`:** confirms after `2` consecutive sensor crossings (disagreement or balance) OR `2` consecutive actuator crossings.
- **`separate_three`:** confirms after `2` consecutive sensor crossings OR `3` consecutive actuator crossings.

Each replicate uses a held-out reshuffled `actuator_offset` onset (magnitude `0.35`, drawn via `fault_benchmark._schedules` with key `meter-persistence/{seed}`) and a disjoint 4-stream seed block starting at `20263501` (strictly disjoint from the fixture, `fault_benchmark` calibration/evaluation blocks, and the confirmation block). Each replicate evaluates:

- Paired no-fault control plus `3` dimensionless actuator-offset durations: `0.5`, `1.0`, and `3.0` dimensionless units (`1`, `2`, and `6` grid intervals at `output_step = 0.5`).
- Stationary Gaussian AR(1) actuator-meter noise with lag-one correlation `rho` in `{0.0, 0.5, 0.9}` preserving marginal variance (`scale = sqrt(1 - rho^2)`).
- Both **endpoint-inclusive** detection credit (`start <= first_alarm <= end` and strictly before any matched control alarm) and strictly **before-end** detection credit (`first_alarm < end`).
- Pre-simulation work budget ceiling: `MAX_PERSISTENCE_SUBSTEPS = 3_500_000` (default `--replicates 12`, CI smoke `--replicates 1`, opt-in full sweep up to `--replicates 512`).

---

## 2. Verified Software Results on `examples/common_cause_fault_fixture.json`

All tables below were verified directly on 2026-12-08 against `src/wombmodels/alarm_persistence.py` with `verify-bundle --strict` (`bytes_verified = true`).

### 2.1 Default run (`--replicates 12`, `120` ODE runs: `72` calibration + `48` evaluation)

```sh
PYTHONPATH=src python3 -B -m wombmodels benchmark-alarm-persistence --config examples/common_cause_fault_fixture.json --replicates 12 --out artifacts/alarm-persistence-default
PYTHONPATH=src python3 -B -m wombmodels verify-bundle --strict --bundle artifacts/alarm-persistence-default
PYTHONPATH=src python3 -B -m wombmodels rerun-bundle --bundle artifacts/alarm-persistence-default --out artifacts/alarm-persistence-default-rerun
```

- **Control false alarms (`12` paired controls):** `rho = 0.0`: `0/12` across all 3 rules; `rho = 0.5`: `1/12` across all 3 rules; `rho = 0.9`: `1/12` across all 3 rules.
- **Short-offset separation at `rho = 0.0`, duration `1.0` dimensionless units:** `separate_two` confirms `12/12` before end (`12/12` endpoint-inclusive), whereas `separate_three` confirms only `1/12` before end despite `12/12` endpoint-inclusive credit (at `rho = 0.5` and `rho = 0.9`, `0/12` before end vs `11/12` endpoint-inclusive).

### 2.2 Full opt-in stress sweep (`--replicates 512`, `2,120` ODE runs: `72` calibration + `2,048` evaluation)

Verified against closed PR #3 (`25d33dd`) with exact integer agreement across all `27` cells (`52.10 s` runtime, `2,041,560 <= 3,500,000` substeps):

| AR(1) `rho` | False alarms (`current` / `separate_two`) | False alarms (`separate_three`) | Duration `0.5`: `2-sample` vs `3-sample` before-end (inclusive) | Duration `1.0`: `2-sample` vs `3-sample` before-end (inclusive) | Duration `3.0`: `2-sample` vs `3-sample` before-end (inclusive) |
| ---: | ---: | ---: | --- | --- | --- |
| `0.0` | `5 / 512` | `1 / 512` | `6 (508)` vs `0 (6)` | `508 (508)` vs `6 (511)` | `508 (508)` vs `511 (511)` |
| `0.5` | `46 / 512` | `6 / 512` | `5 (493)` vs `0 (5)` | `493 (493)` vs `5 (508)` | `493 (493)` vs `508 (508)` |
| `0.9` | `109 / 512` | `58 / 512` | `2 (450)` vs `0 (4)` | `450 (450)` vs `4 (479)` | `450 (450)` vs `479 (479)` |

Increasing the actuator confirmation window from `2` to `3` consecutive samples reduces control false alarms across every correlation level (`5 -> 1`, `46 -> 6`, `109 -> 58`), yet at `rho = 0.9` the 3-sample rule still triggers false alarms in `58/512` (`11.3%`) of no-fault controls while failing to confirm `1.0`-unit offsets before they end (`6/512` at `rho = 0.0`, `5/512` at `rho = 0.5`, `4/512` at `rho = 0.9`, masked if only endpoint-inclusive scoring is inspected).

---

## 3. Published Bundle Inventory & Standalone Rerun Contract

Bundle kind: `dimensionless_alarm_persistence_benchmark` (registered in `KNOWN_BUNDLE_KINDS`, `DIMENSIONLESS_BUNDLE_KINDS`, and `RERUN_ENTRY_POINTS` as `benchmark-alarm-persistence/1`).

- **Declared rerun inputs:** `source_config.json` (`-> config.json`) and `persistence_plan.json` (`-> persistence_plan.json`, containing `{"schema_version": 1, "replicates": <int>}`).
- **Published files (`7` receipt-declared files + `receipt.json`):** `source_config.json`, `persistence_plan.json`, `confirmation_runs.csv`, `persistence_summary.csv`, `alarm_persistence_report.json`, `REPORT.md`, and `reproduction_plan.json`.
- **Preflight tamper guards:** `rerun-bundle` cross-validates `persistence_plan.json` against `receipt["metadata"]["replicates"]`, checks `variant == "synthetic"` and all three non-clinical/non-biological limitation flags, and runs the isolated `python -I -B` runner to verify exact byte identity across fresh and relocated bundles.

## 4. Explicit Limits

1. All quantities are synthetic dimensionless numbers from the T29 fixture; zero physical time, flow, or pressure units are assigned.
2. In-memory threshold fitting assumes the simulated `4x` noise multiplier is known a priori and tests only one offset magnitude (`0.35`) and fixed candidate multipliers `{1, 2, 4}`.
3. Exact-byte `rerun-bundle` verification establishes deterministic software reproduction only, never physical alarm reliability or clinical safety.
4. Zero biological or clinical gates (`G1`–`G8`) advance.
