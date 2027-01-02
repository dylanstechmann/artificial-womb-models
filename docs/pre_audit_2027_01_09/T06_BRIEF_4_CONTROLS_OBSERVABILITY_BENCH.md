# UNSENT Specialist Review Brief 4 — Ovine Observability, Closed-Loop Control & Nonliving Benchtop Bridge (`T06` Track 4)

**Status:** **UNSENT INTERNAL DRAFT** (`no_author_contact = true`; no author, institution, clinician, vendor, or reviewer has been contacted; sending requires a separate explicit owner instruction).
**Target reviewer role:** Systems/control engineering, causal state estimation, biomedical metrology, and safety/reliability engineering ([UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](../../UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md)).
**Authorship & epistemic boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. All twins, EKF/UKF/NUTS audits, and failover benchmarks below are **agent-run** on explicitly synthetic `Ovis aries` conditioning fixtures (invented numerical parameters, **not** physiological calibration); independent external specialist review (`T05`/`T06`) remains pending. Strictly non-clinical: `biological_gates_advanced: 0` (`G1`–`G8` unchanged), `oracle_ground_truth_available_in_deployment: false`, `clinical_setpoints: false`, `protocol_instruction: false`, `procurement_authorized: false`, `all_prices_null: true`, `cross_species_pooling: false`, `simulation_only: true`.

---

## 1. Systems-Engineering Review Question

Across partial-support and support-handoff intervals (`G3` / `M14`–`M16`), what minimum independent sensor topology is mathematically required to separate hidden circulatory redistribution, bypass shunting, membrane fouling, handoff trauma, and correlated sensor bias — and does a zero-biology water/glycerol mock-circulation loop (MCL) ingestion and fault-injection bridge provide an honest, guardrail-compliant path to close the `M22 -> M23` computer↔bench metrology loop before any biological work?

We ask for a claim-by-claim **accept / revise / insufficient** verdict on our observability proofs, control-failover bounds, and unpriced channel contracts — not controller certification or clinical operating limits.

---

## 2. Quantified Observability, Control & Bayesian Counterexample Results

All core twins, estimators, and controllers run in 100% pure Python stdlib (`dependencies = []`) with deterministic SHA-256 receipts (`verify-bundle --strict`) and exact-byte `rerun-bundle` replay across all `46` standalone bundle kinds. External MCMC/sweep studies live strictly under `scripts/colab/` and are replayed deterministically in pure stdlib (`< 1e-9` witness parity).

### A. Synthetic Dimensional Ovine Twins & Phase-Scoped Channel Ledger (`T36–T39`, `R-11`/`R-13`/`R-15`/`R-17`)
- **Structural confounding proofs:** `T38` (`ovine-observability-model`) proves exact IEEE 754 binary64 `0.0` bulk confounding across branch-resistance swap and bypass-shunt vs. membrane-fouling (`4/6` pairs separated on `30` bulk channels vs. `6/6` only with regional `DO2` + pre-remixing exchange). `T39` (`ovine-handoff-compatibility-model`) proves exact `0.0` post-settle bulk identity across `staged`, `abrupt`, `late`, and `overshoot_settle` handoffs while transient peak pressure and cumulative cerebral `DO2` diverge (`<= 1.99e-13 mL` conservation).
- **Dual-role unpriced ledger (`dimensional-measurement-ledger`, `R-17`):** Consolidates `T38`/`T39` into `16` normalized entries (`5` unique required, `6` proven-insufficient-alone, `all_prices_null: true`), explicitly preserving `arterial_pressure_mmHg` as required during `T39:handoff_transient` yet `0.0` bulk-confounded during `T38:steady_state_observability` and `T39:post_settle`.
- **Empirical `T35`/`T38` grounding (`R-04`, `R-05`, `R-09`, `R-10`, `R-14`):** Forensic audits of `Cao 2025` (`CCO`/`RVCO` drop vs. flat `HR`/`MCA PI`), `Castaldi 2025` (`<110 dGA` `DO2` drop without FHR surge), `Minns 2026` (global `DO2` up while cerebral `DO2` falls), `Morrison 2026`, `Çanga 2026`, `Binder 2026` (fat-free mass masked by body weight), and `Wu 2026` (`RI`/`PI` invariance) document real-world boundary-metric blindness.

### B. Module 3B (Causal EKF/UKF & FIM/CRLB, `R-24`) & Module 3C (Closed-Loop Control & Failover, `R-25`)
- **Module 3B (`causal-state-estimation-benchmark`, `6/6` pinned checks):** Continuous-discrete Joseph-form EKF (`< 1e-9` exact Kalman match) and positive-weight box-corner secant UKF (`< 1e-11`) over read-only `T37`/`T38` prove exact 4-regime FIM rank progression: **`bulk_only = 2/4`**, **`regional = 3/4`**, **`pre_remixing = 3/4`**, **`full_combined = 4/4`** (`cond = 1292.15`, finite CRLB `f_shunt = 0.00999`, `fouling = 0.01233`, `r_cer_share = 0.00480`, `delta_r_u = 0.15863 mmHg·s/mL`). Calibrated Monte Carlo confirms `50%` dropout doubles RMSE (`0.0791 -> 0.1757` EKF, `0.0722 -> 0.1517` UKF), while fail-closed intake rejects **`6/6`** cross-sectional cards (`Peers`, `Usuda`, `Church`, `Ollivier`).
- **Module 3C (`closed-loop-ap-control-benchmark`, `6/6` pinned checks):** Unifies Module 3A 3-law hemolysis + Module 3B causal online EKF over `T37`/`T38`/`T39`:
  - `full_combined` supervisory (`RMSE 0.1670`, cost `1.088`) outperforms `bulk_only` (`0.2679`, `1.666`) and unguarded `reactive_bulk_pi` (`239.65`) on simultaneous 4-fault perturbations (`0.0` zero-control diff; `<= 8.53e-14 mL` conservation).
  - Strictly monotone 5-point pump-assist sweep (`0 -> 18 mmHg`) quantifies the flow gain (`0.531 -> 1.172 mL/s`) vs. cerebral-steal (`min cerebral DO2 0.0111 -> 0.0069 mL/s`) and Giersiepen hemolysis (`1.98e-6 -> 2.81e-1`) wall.
  - AR(1) post-alarm failover (`k = 3` vs. `k = 2`) prevents collapse (`0` collapses, `100%` bias detection, cost `1.958–3.094` vs. reactive PI `451.2–518.4`, cutting `rho = 0.9` false alarms `6/24 -> 2/24`).

### C. Wave F Study 3.2 (`60,000`-Draw `NumPyro` NUTS) & Study 3.4B (`100,000`-Scenario Sweep, `R-26`)
Executed externally on Colab (`float64`, `0` divergences, `max R-hat <= 1.006`, `8/8` forward/LL/CRLB witnesses `< 1e-9` pure-stdlib verified; [COLAB_GPU_COUNTEREXAMPLE_STUDIES_2026-12-29.md](../COLAB_GPU_COUNTEREXAMPLE_STUDIES_2026-12-29.md)):
- **Global Banana Ridge (`Study 3.2`):** `bulk_only` produces a nonlinear `corr(f_shunt, fouling) = +0.999` posterior ridge with `r_cer_share` contraction `0.00`. Opposite-end ridge twins (`05`/`06` in `examples/colab_counterexamples/`) differ by only **`0.719 nats`** on bulk channels vs. **`5,225.1 nats`** on `full_combined`, while hiding **`3.69×` different cerebral `DO2`** (`0.00628` vs. `0.02315 mL/s`).
- **Unmodeled Flow-Drift False Reassurance:** Adding `+0.10 mL/s` unmodeled flow bias preserves tight `0.96–0.97` posterior contraction yet shifts `delta_r_u` by **`-1.115 mmHg·s/mL`** (`0/4` true values inside 90% CI) — proving tight uncertainty intervals cannot substitute for independent redundant flow/mass-balance checks.
- **`T39` Post-Settle Washout & Replayed Counterexamples:** Observing post-settle only (`[38, 60] s`) collapses `peak_overshoot_extra_ru` contraction from `93.2%` to **`3.8%`**. On mined stealth-bias counterexample `02`, `failover_guarded` cuts cost **`198×`** vs. `reactive_bulk_pi` (`12.95` vs. `2,562.43`).

### D. Bridging to a Zero-Biology Mock-Circulation Loop (`M14`/`M15`/`M22 -> M23`, Wave I Scope)
Explicitly authorized by [PROGRAM_PLAN.md](../../PROGRAM_PLAN.md) (*"Use a nonliving bench only for a specific justified metrology/resource question"*), Wave I adds: (1) a pure-stdlib non-biological water/38% glycerol (`Hb = 0`) MCL digital twin + fail-closed DAQ CSV ingestion and `M22` discrepancy-audit CLI (`mcl_benchtop_bridge.py`, `mcl_benchtop_audit.py`), adding tubing dead-time, Clark/optical probe lag (`tau_sensor`), `T29` common-cause/shadow mass-balance residuals, and `M15` pump/gas-supply continuity transients; (2) an open vendor-neutral unpriced phantom schematic disaggregating the rank-deficient lumped `inline_sensors` node in `v2`/`v3` schematics; and (3) a machine-checkable Requirements-to-Verification Traceability Matrix (`rtm-audit`) and greedy D-optimal sensor-addition OED catalog (`oed-test-matrix-benchmark`).

---

## 3. Interactive Verification — Live Explorer Deep-Links

Open locally (`python3 -m http.server --directory docs/explorer 8080`) or via GitHub Pages once merged to `main` (`https://dylanstechmann.github.io/artificial-womb-models/`):

- **4-Regime Sensor Observability & Study 3.2 Banana Ridge (Twin A vs. B):** [Studio 5 — Observability & Ridge](../explorer/index.html#studio=ovine&preset=ridge) (`#studio=ovine&preset=ridge`)
- **Closed-Loop Control, 6 Mined Counterexamples & Pump/AR(1) Pareto:** [Studio 5 — Control & Failover](../explorer/index.html#studio=ovine&preset=control) (`#studio=ovine&preset=control`)
- **Platform Concept Schematics (`v1`/`v2`/`v3`, inspecting lumped `inline_sensors`):** [Studio 1 — Schematics](../explorer/index.html#studio=evidence&preset=schematics) (`#studio=evidence&preset=schematics`)
- **3D Trajectory Inspector — `T38` 4-World Observability:** [Studio 6 — T38 Observability](../explorer/index.html#studio=trajectories&preset=T38_ovine_observability) (`#studio=trajectories&preset=T38_ovine_observability`)
- **3D Trajectory Inspector — `T39` Handoff Compatibility:** [Studio 6 — T39 Handoff](../explorer/index.html#studio=trajectories&preset=T39_ovine_handoff_compatibility) (`#studio=trajectories&preset=T39_ovine_handoff_compatibility`)

---

## 4. Requested Specialist Decisions (`accept / revise / insufficient`)

1. **Minimum sensor & dual-role channel contract (`R-02`, `R-17`, `R-24`, `R-26 [Study 3.2]`):** Do the FIM rank `2 -> 4` proof, the `0.999` `bulk_only` banana ridge (`3.69×` hidden cerebral `DO2`), and the `T39` post-settle washout (`3.8%` vs. `93.2%`) establish that pre-remixing exchange, regional branch perfusion, and transient handoff channels are non-optional before any physical metrology spec?
2. **Closed-loop safety & AR(1) failover boundaries (`R-25`, `R-26 [Study 3.4B]`):** Are `k = 3` correlated-noise confirmation persistence, pump-assist cerebral-steal bounds, and unmodeled-drift residual guards sufficient first-order fault-handling criteria, or which common-cause / probe-lag failure classes remain under-constrained?
3. **Zero-biology MCL benchtop bridge (`M14`/`M15`/`M22`):** Do you concur that testing `VA`/`VAA` `d^-4` hydraulics, `Hb = 0` Henry-law `NTU` mass balance, `T38`/`T39` confounding, probe lag, and failover on a non-biological water/glycerol mock loop provides rigorous metrology verification without making premature biological or clinical claims?

**Primary source & software credits:** Cao et al. (2025), Castaldi et al. (2025), Kosaka et al. (2025), Cohen et al. (2024), Minns et al. (2026), Morrison et al. (2026), Charest-Pekeski et al. (2022), Villanueva-Baxarias et al. (2025), Roberts et al. (2020), Binder et al. (2025/2026), Wu et al. (2026), Çanga et al. (2026); JAX (Bradbury et al.) and NumPyro (Phan et al. 2019), external only.
