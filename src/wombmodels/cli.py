"""Offline artifact commands. Inputs never select hardware or executable code."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .artifacts import InputError
from .bundle_verification import publish_verification_receipt, verify_bundle
from .desk import desk_status
from .design_sweep import sweep
from .developmental_models import simulate_mechanics, simulate_transport
from .evidence import evidence_report
from .exchange import simulate
from .growth_scaling import growth_scaling
from .growth_mechanics import growth_mechanics
from .habitat_interface import habitat_interface
from .habitat_duty_sweep import habitat_duty_sweep
from .habitat_occupancy import habitat_occupancy_rollup
from .habitat_stress import habitat_stress_matrix
from .settlement import emit_settlement_contribution
from .settlement_multisite import emit_settlement_multisite
from .settlement_003 import emit_settlement_003
from .settlement_004 import emit_settlement_004
from .settlement_005 import emit_settlement_005
from .settlement_006 import emit_settlement_006
from .settlement_007 import emit_settlement_007
from .mechanical_twin import mechanical_twin
from .reciprocal_twin import reciprocal_twin
from .sensor_failover import sensor_failover
from .acquisition_spec import acquisition_spec
from .platform_requirements import platform_requirements
from .identifiability import analyze
from .reproduction import rerun_bundle
from .spatial_delivery import spatial_delivery
from .whole_path_twin import whole_path_twin
from .visualizations import publish_visualization
from .hori_source import audit_hori_source
from .fattahi_source import audit_fattahi_source
from .crest_linkage import audit_crest_linkage
from .collection_accounting import collection_accounting
from .common_cause_fault import common_cause_fault
from .fault_benchmark import DEFAULT_REPLICATES, benchmark_fault_detectors
from .alarm_persistence import (
    DEFAULT_REPLICATES as ALARM_PERSISTENCE_DEFAULT_REPLICATES,
    benchmark_alarm_persistence,
)
from .multi_unit_contention import _run_experiment as run_multi_unit_contention
from .transition_demand import transition_demand
from .station_observability import station_observability
from .kosaka_source import audit_kosaka_source
from .baldauf_source import audit_baldauf_source
from .bryant_source import audit_bryant_source
from .canga_source import audit_canga_source
from .castaldi_source import audit_castaldi_source
from .hoyos_banchon_source import audit_hoyos_banchon_source
from .loza_source import audit_loza_source
from .machrafi_source import audit_machrafi_source
from .minns_source import audit_minns_source
from .naseh_source import audit_naseh_source
from .schoenmakers_source import audit_schoenmakers_source
from .cao_source import audit_cao_source
from .jernej_source import audit_jernej_source
from .binder_source import audit_binder_source
from .wu_source import audit_wu_source
from .heyer_2024_source import audit_heyer_2024_source
from .heyer_2025_source import audit_heyer_2025_source
from .nanog_embryo_source import audit_nanog_embryo_source
from .bioprinted_trophoblast_source import audit_bioprinted_trophoblast_source
from .cohen_source import audit_cohen_source
from .villanueva_source import audit_villanueva_source
from .morrison_source import audit_morrison_source
from .heyer_2026_source import audit_heyer_2026_source
from .erlich_source import audit_erlich_source
from .charest_pekeski_source import audit_charest_pekeski_source
from .de_boer_source import audit_de_boer_source
from .kurimoto_source import audit_kurimoto_source
from .blauvelt_source import audit_blauvelt_source
from .yu_2026_source import audit_yu_2026_source
from .schubert_source import audit_schubert_source
from .cue_divergence import cue_divergence
from .mechanical_cue import mechanical_cue
from .measurement_ledger import measurement_ledger
from .dimensional_measurement_ledger import dimensional_measurement_ledger
from .inventory_audit import audit_inventory
from .shunt_redistribution import shunt_redistribution
from .ovine_partial_support import ovine_partial_support
from .ovine_support_extensions import ovine_support_extensions
from .ovine_observability import ovine_observability
from .ovine_handoff_compatibility import ovine_handoff_compatibility
from .roelofsen_source import audit_roelofsen_source
from .guo_source import audit_guo_source
from .yolk_sac_source import audit_yolk_sac_source
from .boundary_source import audit_boundary_source
from .mathiesen_source import audit_mathiesen_source
from .mouse_length_splits import audit_mouse_length_splits
from .numerical_verification import (
    verify_mechanics_accuracy,
    verify_transport_accuracy,
    verify_transport_matrix,
)
from .observations import observation_report
from .phenotype_intake import phenotype_report
from .transport_identifiability import transport_identifiability
from .benchmarks.placental_transport import placental_transport_benchmark
from .benchmarks.guo_relaxation_audit import niche_relaxation_benchmark
from .benchmarks.avascular_diffusion_audit import avascular_diffusion_benchmark
from .benchmarks.carbon_partitioning_audit import carbon_partitioning_benchmark
from .benchmarks.ap_oxygenator_audit import ap_oxygenator_benchmark
from .benchmarks.state_estimation_audit import causal_state_estimation_benchmark
from .benchmarks.closed_loop_control_audit import closed_loop_ap_control_benchmark
from .benchmarks.mcl_benchtop_audit import benchtop_mcl_audit
from .benchmarks.vascular_onset_audit import vascular_onset_benchmark
from .benchmarks.oed_matrix_audit import oed_test_matrix_benchmark
from .benchmarks.rtm_audit import rtm_audit


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evidence and synthetic artificial-gestation research fixtures")
    commands = parser.add_subparsers(dest="command", required=True)
    evidence = commands.add_parser(
        "evidence-report",
        help="Validate a reviewed evidence ledger and emit CSV tables plus an offline SVG/HTML Gestation Coverage & Failure-Wall Atlas",
    )
    evidence.add_argument("--ledger", type=Path, required=True)
    evidence.add_argument("--out", type=Path, required=True)
    observations = commands.add_parser("validate-observations", help="Validate source-linked developmental observations and preserve exact-unit groups")
    observations.add_argument("--dataset", type=Path, required=True,
                               help="Dataset card and observation records in observation-dataset.schema.json format")
    observations.add_argument("--source-root", type=Path,
                               help="Optional local source directory; hashes only declared relative local_path files")
    observations.add_argument("--out", type=Path, required=True)
    mouse_length_splits = commands.add_parser(
        "audit-mouse-length-splits",
        help="Audit held-out mouse embryo length groups and compare their means with interpolation")
    mouse_length_splits.add_argument("--dataset", type=Path, required=True)
    mouse_length_splits.add_argument(
        "--workbook", type=Path,
        help="Optionally verify Panel e against the pinned publisher XLSX")
    mouse_length_splits.add_argument("--out", type=Path, required=True)
    phenotypes = commands.add_parser("validate-phenotypes", help="Audit individual phenotype coverage, exclusions and experiment/source hierarchy; no effect estimation")
    phenotypes.add_argument("--dataset", type=Path, required=True)
    phenotypes.add_argument("--source-root", type=Path)
    phenotypes.add_argument("--out", type=Path, required=True)
    source_audit = commands.add_parser("audit-hori-source", help="Audit the pinned Hori 2024 Figure 5G workbook offline; no model fit")
    source_audit.add_argument("--workbook", type=Path, required=True)
    source_audit.add_argument("--out", type=Path, required=True)
    functional_audit = commands.add_parser("audit-fattahi-source", help="Audit pinned Figure 2 functional readouts offline; no pairing or model fit")
    functional_audit.add_argument("--workbook", type=Path, required=True)
    functional_audit.add_argument("--out", type=Path, required=True)
    accounting = commands.add_parser("collection-accounting", help="Construct dimensionless concentration/inventory/collection ambiguities; no biological fit")
    accounting.add_argument("--config", type=Path, required=True)
    accounting.add_argument("--out", type=Path, required=True)
    native_audit = commands.add_parser("audit-roelofsen-source", help="Recover pinned embedded native Prism CSV tables offline; no saved analysis or model fit")
    native_audit.add_argument("--supplement", type=Path, required=True)
    native_audit.add_argument("--out", type=Path, required=True)
    human_perfusion_audit = commands.add_parser("audit-mathiesen-source", help="Audit pinned human placental perfusion concentrations offline; preserve time, run mapping and source-validity windows without fitting")
    human_perfusion_audit.add_argument("--article", type=Path, required=True)
    human_perfusion_audit.add_argument("--workbook", type=Path, required=True)
    human_perfusion_audit.add_argument("--table1", type=Path, required=True,
                                       help="Pinned PLOS Table 1 image containing run ID, antagonist group and acceptable-duration mapping")
    human_perfusion_audit.add_argument("--success-table", type=Path, required=True,
                                       help="Pinned PLOS S1 Table DOCX for the broader selection funnel")
    human_perfusion_audit.add_argument("--s3-table", type=Path, required=True,
                                       help="Pinned PLOS S3 Table DOCX for a non-joining candidate key-set screen")
    human_perfusion_audit.add_argument("--out", type=Path, required=True)
    niche_audit = commands.add_parser("audit-guo-source", help="Audit pinned niche mechanical/profile cells and candidate developmental percentages; no fit or pairing")
    niche_audit.add_argument("--workbook", type=Path, required=True)
    niche_audit.add_argument("--out", type=Path, required=True)
    yolk_audit = commands.add_parser("audit-yolk-sac-source", help="Audit pinned mouse yolk-sac readout cells and source timing; no unit inference or fit")
    yolk_audit.add_argument("--workbook", type=Path, required=True)
    yolk_audit.add_argument("--out", type=Path, required=True)
    boundary_audit = commands.add_parser("audit-boundary-source", help="Audit pinned native boundary/growth source CSV linkage offline; no biological identity inference or fit")
    boundary_audit.add_argument("--archive", type=Path, required=True)
    boundary_audit.add_argument("--out", type=Path, required=True)
    crest_audit = commands.add_parser("audit-crest-linkage", help="Audit pinned early-interface sample pools and annotation labels offline; no phenotype fit")
    crest_audit.add_argument("--sdrf", type=Path, required=True)
    crest_audit.add_argument("--archive", type=Path, required=True)
    crest_audit.add_argument("--out", type=Path, required=True)
    transport_diagnostic = commands.add_parser("transport-identifiability", help="Construct dimensionless core-only and equilibrium observation ambiguities; no empirical fit")
    transport_diagnostic.add_argument("--config", type=Path, required=True)
    transport_diagnostic.add_argument("--out", type=Path, required=True)
    growth_model = commands.add_parser("growth-scaling-model", help="Run the dimensionless growth-paced capacity-scaling exchange fixture; no empirical fit")
    growth_model.add_argument("--config", type=Path, required=True)
    growth_model.add_argument("--out", type=Path, required=True)
    mechanics_model = commands.add_parser("growth-mechanics-model", help="Run the dimensionless growth-accommodation wall fixture; no empirical fit")
    mechanics_model.add_argument("--config", type=Path, required=True)
    mechanics_model.add_argument("--out", type=Path, required=True)
    mechanical = commands.add_parser("mechanical-twin-model", help="Run the dimensionless coupled mechanical twin; no empirical fit")
    mechanical.add_argument("--config", type=Path, required=True)
    mechanical.add_argument("--out", type=Path, required=True)
    acquisition = commands.add_parser("acquisition-spec-model", help="Compute the dimensionless minimum-measurement acquisition specification from the twin; no empirical fit")
    acquisition.add_argument("--config", type=Path, required=True)
    acquisition.add_argument("--out", type=Path, required=True)
    platform = commands.add_parser("platform-requirements-model", help="Turn the published acquisition specification into the dimensionless capability worksheet; prices stay unknown")
    platform.add_argument("--config", type=Path, required=True)
    platform.add_argument("--spec", type=Path, required=True)
    platform.add_argument("--out", type=Path, required=True)
    spatial_model = commands.add_parser("spatial-delivery-model", help="Run the dimensionless spatial internal-delivery identifiability fixture; no empirical fit")
    spatial_model.add_argument("--config", type=Path, required=True)
    spatial_model.add_argument("--out", type=Path, required=True)
    twin_model = commands.add_parser("whole-path-twin", help="Run the dimensionless whole-path system twin across interface variants; no empirical fit")
    twin_model.add_argument("--config", type=Path, required=True)
    twin_model.add_argument("--out", type=Path, required=True)
    reciprocal = commands.add_parser("reciprocal-twin-model", help="Run the dimensionless damage-gated reciprocal wall/fluidic twin")
    reciprocal.add_argument("--config", type=Path, required=True)
    reciprocal.add_argument("--out", type=Path, required=True)
    failover = commands.add_parser("sensor-failover-model", help="Test dimensionless independent-sensor disagreement and freeze fallback")
    failover.add_argument("--config", type=Path, required=True)
    failover.add_argument("--out", type=Path, required=True)
    common_cause = commands.add_parser(
        "common-cause-fault-model",
        help="Discriminate dimensionless common-sensor and supplement-actuator faults")
    common_cause.add_argument("--config", type=Path, required=True)
    common_cause.add_argument("--out", type=Path, required=True)
    benchmark = commands.add_parser(
        "benchmark-fault-detectors",
        help="Evaluate frozen common-cause fault detectors on held-out onset schedules and paired noise seeds")
    benchmark.add_argument("--config", type=Path, required=True)
    benchmark.add_argument("--out", type=Path, required=True)
    benchmark.add_argument("--replicates", type=int, default=DEFAULT_REPLICATES,
                           help="Number of paired noise seeds at each noise level (default %(default)s)")
    comparison = benchmark.add_mutually_exclusive_group()
    comparison.add_argument("--calibrate-thresholds", action="store_true",
                            help="Compare fixed and control-calibrated thresholds on fresh paired evaluation runs")
    comparison.add_argument("--compare-actuator-thresholds", action="store_true",
                            help="Compare shared and separately fitted actuator thresholds on paired evaluation runs")
    alarm_persist = commands.add_parser(
        "benchmark-alarm-persistence",
        help="Evaluate 2-sample vs 3-sample actuator confirmation across dimensionless offset durations and AR(1) meter-noise correlations")
    alarm_persist.add_argument("--config", type=Path, required=True)
    alarm_persist.add_argument("--out", type=Path, required=True)
    alarm_persist.add_argument(
        "--replicates",
        type=int,
        default=ALARM_PERSISTENCE_DEFAULT_REPLICATES,
        help="Number of paired dimensionless noise replicates (default %(default)s)",
    )
    visualization = commands.add_parser("visualize-twin", help="Render an offline interactive 3D view of a published twin")
    visualization.add_argument("--bundle", type=Path, required=True)
    visualization.add_argument("--out", type=Path, required=True)
    exchange = commands.add_parser("simulate", help="Run a dimensionless, nonphysiologic exchange fixture")
    exchange.add_argument("--config", type=Path, required=True)
    exchange.add_argument("--out", type=Path, required=True)
    observability = commands.add_parser("identifiability-report", help="Analyze dimensionless input/conversion identifiability from a synthetic trajectory")
    observability.add_argument("--config", type=Path, required=True,
                               help="Original exchange fixture configuration")
    observability.add_argument("--trajectory", type=Path, required=True,
                               help="trajectory.csv produced by wombmodels simulate")
    observability.add_argument("--out", type=Path, required=True)
    sweep_parser = commands.add_parser("design-sweep", help="Compare bounded seeded cadence/noise, monitor-fault and event-timing profiles")
    sweep_parser.add_argument("--config", type=Path, required=True)
    sweep_parser.add_argument("--out", type=Path, required=True)
    sweep_parser.add_argument("--replicates", type=int, default=8,
                              help="Replicates per design (1-20; default 8)")
    desk = commands.add_parser("desk-status", help="Read-only discovery of a local ResearchDesk ectogenesis blueprint")
    desk.add_argument("--url", default="http://127.0.0.1:8092")
    transport = commands.add_parser("transport-model", help="Run a dimensionless two-compartment transport theory fixture")
    transport.add_argument("--config", type=Path, required=True)
    transport.add_argument("--out", type=Path, required=True)
    mechanics = commands.add_parser("mechanics-model", help="Run a dimensionless Kelvin–Voigt mechanics theory fixture")
    mechanics.add_argument("--config", type=Path, required=True)
    mechanics.add_argument("--out", type=Path, required=True)
    verification = commands.add_parser(
        "verify-transport", help="Measure dimensionless transport Euler error against a closed-form reference")
    verification.add_argument("--config", type=Path, required=True)
    verification.add_argument("--out", type=Path, required=True)
    mechanics_verification = commands.add_parser(
        "verify-mechanics", help="Check dimensionless mechanics against a closed-form piecewise-load reference")
    mechanics_verification.add_argument("--config", type=Path, required=True)
    mechanics_verification.add_argument("--out", type=Path, required=True)
    matrix_verification = commands.add_parser(
        "verify-transport-matrix", help="Check transport Euler convergence across seven dimensionless rate regimes")
    matrix_verification.add_argument("--config", type=Path, required=True)
    matrix_verification.add_argument("--out", type=Path, required=True)
    verify_bundle_parser = commands.add_parser(
        "verify-bundle",
        help="Verify a published bundle's receipt, files, parent ancestry and declared dependencies")
    verify_bundle_parser.add_argument("--bundle", type=Path, required=True)
    verify_bundle_parser.add_argument(
        "--strict",
        action="store_true",
        help=(
            "also fail on undeclared files, unknown bundle kinds, and legacy pre-Wave-D "
            "placental/niche bundles that omit Wave D verification gates"
        ),
    )
    verify_bundle_parser.add_argument("--receipt-out", type=Path,
                                      help="new external file for a deterministic verification receipt")
    rerun = commands.add_parser(
        "rerun-bundle",
        help="Bounded offline exact-byte rerun of a supported synthetic or clean-checkout D29 benchmark bundle (records execution.failure_category on nonzero child exits)")
    rerun.add_argument("--bundle", type=Path, required=True)
    rerun.add_argument("--out", type=Path, required=True, help="new report directory")
    rerun.add_argument(
        "--root",
        type=Path,
        default=None,
        help="repository checkout root for D29 tracked-input reruns (needed for wheel installs; zero-tracked-input benchmarks do not require it)",
    )
    multi = commands.add_parser("multi-unit-contention-model",
                                help="Run the multi-unit shared-reservoir contention experiment")
    multi.add_argument("--config", type=Path, required=True)
    multi.add_argument("--out", type=Path, required=True)
    transition = commands.add_parser("transition-demand-model",
                                     help="Run the concurrent transition demand experiment")
    transition.add_argument("--config", type=Path, required=True)
    transition.add_argument("--out", type=Path, required=True)
    station = commands.add_parser(
        "station-observability-model",
        help="Run the delay-matched shared-station observability counterexample")
    station.add_argument("--config", type=Path, required=True)
    station.add_argument("--out", type=Path, required=True)
    cue = commands.add_parser(
        "cue-divergence-model",
        help="Run the stage-gated developmental-cue and tissue-use divergence counterexample")
    cue.add_argument("--config", type=Path, required=True)
    cue.add_argument("--out", type=Path, required=True)
    kosaka = commands.add_parser(
        "audit-kosaka-source",
        help="Audit pinned Kosaka et al. (2025, PMC13608272) EXTEND heparin-free JATS XML offline")
    kosaka.add_argument("--source", type=Path, required=True)
    kosaka.add_argument("--out", type=Path, required=True)
    minns = commands.add_parser(
        "audit-minns-source",
        help="Audit pinned Minns et al. (2026, PMC13669406) fetal-sheep MRI shunting JATS XML offline")
    minns.add_argument("--source", type=Path, required=True)
    minns.add_argument("--out", type=Path, required=True)
    machrafi = commands.add_parser(
        "audit-machrafi-source",
        help="Audit pinned Machrafi et al. (2026, PMC13607996) first-trimester human umbilical-vein XML + S4 workbook offline")
    machrafi.add_argument("--xml", type=Path, required=True)
    machrafi.add_argument("--workbook", type=Path, required=True)
    machrafi.add_argument("--out", type=Path, required=True)
    loza = commands.add_parser(
        "audit-loza-source",
        help="Audit pinned Loza et al. (2026, PMC13505339) human ex-vivo placental perfusion Table 1 JATS XML offline")
    loza.add_argument("--source", type=Path, required=True)
    loza.add_argument("--out", type=Path, required=True)
    castaldi = commands.add_parser(
        "audit-castaldi-source",
        help="Audit pinned Castaldi, Davey, Flake et al. (2025, PMC12696492) CHOP EXTEND cord-traction Table 1 JATS XML offline")
    castaldi.add_argument("--source", type=Path, required=True)
    castaldi.add_argument("--out", type=Path, required=True)
    schoenmakers = commands.add_parser(
        "audit-schoenmakers-source",
        help="Audit pinned Schoenmakers et al. (2025, PMC12304831) betamethasone human placental perfusion Tables 1-3 JATS XML offline")
    schoenmakers.add_argument("--source", type=Path, required=True)
    schoenmakers.add_argument("--out", type=Path, required=True)
    bryant = commands.add_parser(
        "audit-bryant-source",
        help="Audit pinned Bryant et al. (2025, PMC12817888) pritelivir human placental perfusion Tables 1-3 JATS XML offline")
    bryant.add_argument("--source", type=Path, required=True)
    bryant.add_argument("--out", type=Path, required=True)
    baldauf = commands.add_parser(
        "audit-baldauf-source",
        help="Audit pinned Baldauf et al. (2026, PMC13672080) human fetal brain MRI & placental pathology Tables 1-3 JATS XML offline")
    baldauf.add_argument("--source", type=Path, required=True)
    baldauf.add_argument("--out", type=Path, required=True)
    canga = commands.add_parser(
        "audit-canga-source",
        help="Audit pinned Canga et al. (2026, PMC13409101) human intrahepatic umbilical-portal anastomosis & LO-FGR Tables 1-5 JATS XML offline")
    canga.add_argument("--source", type=Path, required=True)
    canga.add_argument("--out", type=Path, required=True)
    hoyos_banchon = commands.add_parser(
        "audit-hoyos-banchon-source",
        help="Audit pinned Hoyos Banchon et al. (2025, PMC12583208) ex vivo human umbilical cord ECMO cannulation Table 1 JATS XML offline")
    hoyos_banchon.add_argument("--source", type=Path, required=True)
    hoyos_banchon.add_argument("--out", type=Path, required=True)
    naseh = commands.add_parser(
        "audit-naseh-source",
        help="Audit pinned Naseh et al. (2026, PMC13221281) 22-23 wk human periviable ETT & umbilical access Tables 1-4 JATS XML offline")
    naseh.add_argument("--source", type=Path, required=True)
    naseh.add_argument("--out", type=Path, required=True)
    cao = commands.add_parser(
        "audit-cao-source",
        help="Audit pinned Cao et al. (2025, PMC12137034) CHOP EXTEND circuit-resistance clamping Table 1 JATS XML offline")
    cao.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    cao.add_argument("--out", type=Path, required=True)
    jernej = commands.add_parser(
        "audit-jernej-source",
        help="Audit pinned Jernej et al. (2026, PMC12956549) <=600 g SGA vs AGA neonatal & Bayley-III Tables 1-3 JATS XML offline")
    jernej.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    jernej.add_argument("--out", type=Path, required=True)
    binder = commands.add_parser(
        "audit-binder-source",
        help="Audit pinned Binder et al. (2025/2026, PMC13524817) extremely preterm FFM/FM & 1-3 yr Bayley-III Tables 1-3 JATS XML offline")
    binder.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    binder.add_argument("--out", type=Path, required=True)
    wu = commands.add_parser(
        "audit-wu-source",
        help="Audit pinned Wu et al. (2026, PMC13605464) extremely preterm longitudinal MCA Doppler Tables 1-3 & A1-A2 JATS XML offline")
    wu.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    wu.add_argument("--out", type=Path, required=True)
    heyer24 = commands.add_parser(
        "audit-heyer-2024-source",
        help="Audit pinned Heyer et al. (2024, PMC11306982) RWTH Aachen LFC volume-adjustable chamber Tables 1-4 JATS XML offline")
    heyer24.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    heyer24.add_argument("--out", type=Path, required=True)
    heyer25 = commands.add_parser(
        "audit-heyer-2025-source",
        help="Audit pinned Heyer et al. (2025, PMC12417390) RWTH Aachen neonatal vs porcine blood-pump hemolysis Table 1 & Eq 1 JATS XML offline")
    heyer25.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    heyer25.add_argument("--out", type=Path, required=True)
    nanog26 = commands.add_parser(
        "audit-nanog-embryo-source",
        help="Audit pinned Bower et al. (2026, Nature, PMC13716833) human NANOG base-editing XML + MOESM9/10/16 workbooks offline")
    nanog26.add_argument("--xml", type=Path, required=True)
    nanog26.add_argument("--moesm9", type=Path, required=True)
    nanog26.add_argument("--moesm10", type=Path, required=True)
    nanog26.add_argument("--moesm16", type=Path, required=True)
    nanog26.add_argument("--out", type=Path, required=True)
    troph25 = commands.add_parser(
        "audit-bioprinted-trophoblast-source",
        help="Audit pinned Richards et al. (2025, Nat Commun, PMC12432263) bioprinted trophoblast organoid XML + 29-sheet MOESM8 workbook offline")
    troph25.add_argument("--xml", type=Path, required=True)
    troph25.add_argument("--workbook", type=Path, required=True)
    troph25.add_argument("--out", type=Path, required=True)
    cohen24 = commands.add_parser(
        "audit-cohen-source",
        help="Audit pinned Cohen et al. (2024, PMC11582712) CHOP EXTEND preterm lamb brain RNA-seq Tables 1-2 XML + optional GSE275228/ENA counts offline")
    cohen24.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    cohen24.add_argument("--soft", type=Path, default=None, help="Optional pinned GSE275228 family.soft")
    cohen24.add_argument("--ena", type=Path, default=None, help="Optional pinned normalized PRJNA1149839 ena.tsv")
    cohen24.add_argument("--counts", type=Path, default=None, help="Optional pinned GSE275228_rawStarCounts.csv.gz")
    cohen24.add_argument("--out", type=Path, required=True)
    vill25 = commands.add_parser(
        "audit-villanueva-source",
        help="Audit pinned Villanueva-Baxarias et al. (2025, PMC12124859) fetal CoA Doppler Table 1 XML + optional Dataset_S2.csv & Roberts 2020 MOESM10 offline")
    vill25.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    vill25.add_argument("--s2", type=Path, default=None, help="Optional pinned Dataset_S2.csv")
    vill25.add_argument("--roberts-xlsx", type=Path, default=None, help="Optional pinned Roberts 2020 41467_2020_18790_MOESM10_ESM.xlsx")
    vill25.add_argument("--out", type=Path, required=True)
    morr26 = commands.add_parser(
        "audit-morrison-source",
        help="Audit pinned Morrison et al. (2026, PMC13252918) fetal-sheep tadalafil MRI Table 1 JATS XML offline")
    morr26.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    morr26.add_argument("--out", type=Path, required=True)
    heyer26 = commands.add_parser(
        "audit-heyer-2026-source",
        help="Audit pinned Heyer et al. (2026, PMC13593832) RWTH Aachen reperfused human umbilical cord Table 1 JATS XML offline")
    heyer26.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    heyer26.add_argument("--out", type=Path, required=True)
    erlich19 = commands.add_parser(
        "audit-erlich-source",
        help="Audit pinned Erlich et al. (2019, PMC6469945) human placental terminal-villus Table 1 JATS XML + optional Figshare binary STLs offline")
    erlich19.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    erlich19.add_argument("--vasculature-stl", type=Path, default=None, help="Optional pinned Specimen1_Vasculature.stl")
    erlich19.add_argument("--villi-stl", type=Path, default=None, help="Optional pinned Specimen1_Villi.stl")
    erlich19.add_argument("--out", type=Path, required=True)
    charest22 = commands.add_parser(
        "audit-charest-pekeski-source",
        help="Audit pinned Charest-Pekeski et al. (2022, PMC9356302) preterm miniature pig pumped vs pumpless AP Tables 1-2 JATS XML offline")
    charest22.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    charest22.add_argument("--out", type=Path, required=True)
    deboer25 = commands.add_parser(
        "audit-de-boer-source",
        help="Audit pinned de Boer et al. (2025, PMC12411662) Dutch TINY-3 AAPT trial-design qualitative Tables 1-3 JATS XML offline")
    deboer25.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    deboer25.add_argument("--out", type=Path, required=True)
    kurimoto25 = commands.add_parser(
        "audit-kurimoto-source",
        help="Audit pinned Kurimoto et al. (2025, PMC12571632) 22-23 wk periviable NICU survival Tables 1-2 JATS XML offline")
    kurimoto25.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    kurimoto25.add_argument("--out", type=Path, required=True)
    blauvelt25 = commands.add_parser(
        "audit-blauvelt-source",
        help="Audit pinned Blauvelt, Roy et al. (2025, PMC12478335) UCSF silicon-membrane oxygenator JATS XML + DATA S1 DOCX (Tables S1-S5) offline")
    blauvelt25.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    blauvelt25.add_argument("--supplement", "--docx", dest="supplement", type=Path, required=True)
    blauvelt25.add_argument("--out", type=Path, required=True)
    yu26 = commands.add_parser(
        "audit-yu-2026-source",
        help="Audit pinned Yu et al. (2026, Nat Commun, PMC13752276) mouse metabolically reprogrammed blastoids XML + MOESM5/6/7 (+ optional MOESM9) offline")
    yu26.add_argument("--xml", "--source", dest="xml", type=Path, required=True)
    yu26.add_argument("--moesm5", type=Path, required=True)
    yu26.add_argument("--moesm6", type=Path, required=True)
    yu26.add_argument("--moesm7", type=Path, required=True)
    yu26.add_argument("--moesm9", type=Path, default=None, help="Optional pinned 41467_2026_78227_MOESM9_ESM.zip")
    yu26.add_argument("--out", type=Path, required=True)
    schubert26 = commands.add_parser(
        "audit-schubert-source",
        help="Audit pinned Schubert et al. (2026, Pediatr Res, PMC13672049) RWTH Aachen A-Maze-Ox Table 1 JATS XML offline")
    schubert26.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    schubert26.add_argument("--out", type=Path, required=True)
    mech_cue = commands.add_parser(
        "mechanical-cue-model",
        help="Run the anisotropic mechanical boundary-cueing and axis-polarity counterexample")
    mech_cue.add_argument("--config", type=Path, required=True)
    mech_cue.add_argument("--out", type=Path, required=True)
    shunt = commands.add_parser(
        "shunt-redistribution-model",
        help="Run the vascular shunt-redistribution and edema-masking counterexample")
    shunt.add_argument("--config", type=Path, required=True)
    shunt.add_argument("--out", type=Path, required=True)
    ovine_partial = commands.add_parser(
        "ovine-partial-support-model",
        help="Run the synthetic dimensional ovine partial-fetal-support oxygen/CO2/pressure-flow fixture; no calibration or setpoints")
    ovine_partial.add_argument("--config", type=Path, required=True)
    ovine_partial.add_argument("--out", type=Path, required=True)
    ovine_ext = commands.add_parser(
        "ovine-support-extensions-model",
        help="Run the T37 synthetic dimensional ovine partial-support extensions fixture (R_u(t) perturbation, synthetic CO2 buffer, cerebral/visceral branches, fetal shunt); no calibration or setpoints")
    ovine_ext.add_argument("--config", type=Path, required=True)
    ovine_ext.add_argument("--out", type=Path, required=True)
    ovine_obs = commands.add_parser(
        "ovine-observability-model",
        help="Run the T38 synthetic dimensional ovine 4-world observability counterexample (isoresistance redistribution and shunt vs membrane fouling); no calibration, pricing, or setpoints")
    ovine_obs.add_argument("--config", type=Path, required=True)
    ovine_obs.add_argument("--out", type=Path, required=True)
    ovine_handoff = commands.add_parser(
        "ovine-handoff-compatibility-model",
        help="Run the T39 synthetic dimensional ovine support-change handoff compatibility counterexample (staged vs abrupt vs late vs overshoot, settled-identity witness); no calibration, pricing, or setpoints")
    ovine_handoff.add_argument("--config", type=Path, required=True)
    ovine_handoff.add_argument("--out", type=Path, required=True)
    ledger = commands.add_parser(
        "measurement-ledger",
        help="Consolidate verified T25 and T32-T35 bundles into one unpriced measurement-capability ledger")
    ledger.add_argument("--platform", type=Path, required=True)
    ledger.add_argument("--t32", type=Path, required=True)
    ledger.add_argument("--t33", type=Path, required=True)
    ledger.add_argument("--t34", type=Path, required=True)
    ledger.add_argument("--t35", type=Path, required=True)
    ledger.add_argument("--out", type=Path, required=True)
    dim_ledger = commands.add_parser(
        "dimensional-measurement-ledger",
        help="Consolidate verified T36-T39 dimensional ovine bundles into one phase-scoped unpriced dimensional measurement ledger")
    dim_ledger.add_argument("--t36", type=Path, required=True)
    dim_ledger.add_argument("--t37", type=Path, required=True)
    dim_ledger.add_argument("--t38", type=Path, required=True)
    dim_ledger.add_argument("--t39", type=Path, required=True)
    dim_ledger.add_argument("--out", type=Path, required=True)
    inv_audit = commands.add_parser(
        "audit-inventory",
        help="Deterministic read-only audit of all tracked observation cards, source inventories, evidence.json, and EVIDENCE.md table hygiene")
    inv_audit.add_argument("--root", type=Path, default=Path("."))
    inv_audit.add_argument("--out", type=Path, required=True)
    plac_bench = commands.add_parser(
        "placental-transport-benchmark",
        help="Run Benchmark 2A (D29): physically separated ex-vivo human placental transport & partial-identifiability suite on tracked Git data (optional --mathiesen local extension)")
    plac_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/perfusion_observations and config/observations inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    plac_bench.add_argument(
        "--mathiesen",
        type=Path,
        default=None,
        help="Optional external Mathiesen 2020 cell_observations.csv path (never auto-read from artifacts/)",
    )
    plac_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Benchmark 2A bundle",
    )
    niche_bench = commands.add_parser(
        "niche-relaxation-benchmark",
        help="Run Module 1B (D29): viscoelastic/poroelastic niche mechanics & Guo (2026) hold-window truncation vs L^2/D benchmark (optional --guo-profile local extension)")
    niche_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root used only to classify whether opt-in files sit under artifacts/ (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    niche_bench.add_argument(
        "--guo-profile",
        type=Path,
        default=None,
        help="Optional external Guo 2026 profile_cells.csv path (never auto-read from artifacts/)",
    )
    niche_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 1B bundle",
    )
    avasc_bench = commands.add_parser(
        "avascular-diffusion-benchmark",
        help="Run Module 2A (D29): 1D coupled O2/Glucose/Lactate/CO2 reaction-diffusion & Krogh-radius benchmark (optional --bondarenko-dims local extension)",
    )
    avasc_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/observations inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    avasc_bench.add_argument(
        "--bondarenko-dims",
        type=Path,
        default=None,
        help="Optional external Bondarenko 2023 Fig. 1g embryo dimensions CSV path (never auto-read from artifacts/)",
    )
    avasc_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 2A bundle",
    )
    carbon_bench = commands.add_parser(
        "carbon-partitioning-benchmark",
        help="Run the Wave C Module 2B 13C carbon-partitioning and flux-identifiability benchmark (optional local Solmonson 2022 Fig 2 / ED Fig 5 workbooks; never read unless explicitly passed)",
    )
    carbon_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root used only to classify whether opt-in workbooks sit under artifacts/ (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    carbon_bench.add_argument(
        "--solmonson-fig2",
        type=Path,
        default=None,
        help="Optional local Solmonson et al. (2022) MOESM5 Figure 2 .xlsx workbook (never read unless explicitly passed)",
    )
    carbon_bench.add_argument(
        "--solmonson-edfig5",
        type=Path,
        default=None,
        help="Optional local Solmonson et al. (2022) MOESM10 Extended Data Fig 5 .xlsx workbook (never read unless explicitly passed)",
    )
    carbon_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 2B bundle",
    )
    ap_oxy_bench = commands.add_parser(
        "ap-oxygenator-benchmark",
        help="Run Module 3A (D29): Artificial Placenta oxygenator gas-exchange (NTU-eps + 1D axial RK4 ODE), umbilical-cannulation hydraulics (VA vs VAA, term vs periviable wall), wall-shear hemolysis envelope, and Pareto frontier benchmark",
    )
    ap_oxy_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/observations inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    ap_oxy_bench.add_argument("--hoyos-xml", type=Path, default=None, help="Optional external Hoyos Banchon 2025 JATS XML (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument("--blauvelt-xml", type=Path, default=None, help="Optional external Blauvelt/Roy 2025 JATS XML (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument("--blauvelt-docx", type=Path, default=None, help="Optional external Blauvelt/Roy 2025 DATA S1 DOCX (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument("--schubert-xml", type=Path, default=None, help="Optional external Schubert 2026 A-Maze-Ox JATS XML (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument("--heyer2025-xml", type=Path, default=None, help="Optional external Heyer 2025 hemolysis JATS XML (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument("--heyer2026-xml", type=Path, default=None, help="Optional external Heyer 2026 umbilical hemolysis JATS XML (never auto-read from artifacts/)")
    ap_oxy_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 3A bundle",
    )
    state_est_bench = commands.add_parser(
        "causal-state-estimation-benchmark",
        help="Run Module 3B (D29): continuous-discrete EKF/UKF & FIM/CRLB structural observability over read-only T37/T38 ovine dynamics, fail-closed cross-sectional dataset rejection, and tracked/opt-in real time-series state estimation",
    )
    state_est_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked examples/ and config/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    state_est_bench.add_argument(
        "--mathiesen",
        type=Path,
        default=None,
        help="Optional external Mathiesen 2020 cell_observations.csv (never auto-read from artifacts/)",
    )
    state_est_bench.add_argument(
        "--villanueva-s2",
        type=Path,
        default=None,
        help="Optional external Villanueva-Baxarias 2025 Dataset_S2.csv fetal Doppler waveforms (never auto-read from artifacts/)",
    )
    state_est_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 3B bundle",
    )
    closed_loop_bench = commands.add_parser(
        "closed-loop-ap-control-benchmark",
        help="Run Module 3C (D29): coupled closed-loop AP control, hemolysis/cerebral-steal Pareto, T39 handoff transient shaping, and AR(1) post-alarm failover over read-only T37/T38/T39 + Module 3A/3B",
    )
    closed_loop_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked examples/ and config/source_inventories/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    closed_loop_bench.add_argument(
        "--scenario-config",
        type=Path,
        default=None,
        help="Optional external counterexample scenario JSON for deterministic replay across all 5 policies (never auto-read from artifacts/)",
    )
    closed_loop_bench.add_argument(
        "--cao-xml",
        type=Path,
        default=None,
        help="Optional external Cao 2025 EXTEND circuit-resistance JATS XML (never auto-read from artifacts/)",
    )
    closed_loop_bench.add_argument(
        "--castaldi-xml",
        type=Path,
        default=None,
        help="Optional external Castaldi 2025 EXTEND cord-traction JATS XML (never auto-read from artifacts/)",
    )
    closed_loop_bench.add_argument(
        "--kosaka-xml",
        type=Path,
        default=None,
        help="Optional external Kosaka 2025 heparin-free EXTEND JATS XML (never auto-read from artifacts/)",
    )
    closed_loop_bench.add_argument(
        "--charest-xml",
        type=Path,
        default=None,
        help="Optional external Charest-Pekeski 2022 pig AP JATS XML (never auto-read from artifacts/)",
    )
    closed_loop_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 3C bundle",
    )
    benchtop_mcl = commands.add_parser(
        "benchtop-mcl-audit",
        help="Run Module 3D (D29): non-biological mock-circulation-loop (MCL) digital twin, benchtop DAQ CSV M22 ingestion, probe-lag EKF, T29 fault isolation, and M15 continuity drills",
    )
    benchtop_mcl.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/schematics/ and examples/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    benchtop_mcl.add_argument(
        "--mcl-csv",
        type=Path,
        default=None,
        help="Optional external non-biological benchtop DAQ CSV log (never auto-read from artifacts/)",
    )
    benchtop_mcl.add_argument(
        "--calibration-json",
        type=Path,
        default=None,
        help="Optional external unpriced sensor calibration JSON record (never auto-read from artifacts/)",
    )
    benchtop_mcl.add_argument(
        "--rig-config",
        type=Path,
        default=None,
        help="Optional external non-biological MCL rig geometry/fluid config JSON (never auto-read from artifacts/)",
    )
    benchtop_mcl.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 3D benchtop MCL bundle",
    )
    vascular_onset_bench = commands.add_parser(
        "vascular-onset-benchmark",
        help="Run Module 2C (D29): early vascular-onset axial-radial Krogh perfusion-diffusion, Murray microvascular shear, non-cannulability wall, and Starling edema benchmark (strictly species-separated)",
    )
    vascular_onset_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/observations/ and config/source_inventories/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    vascular_onset_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published Module 2C vascular-onset bundle",
    )
    oed_matrix_bench = commands.add_parser(
        "oed-test-matrix-benchmark",
        help="Run OED benchmark (D29): cross-domain Fisher-information (D/A/E-optimal) and Gaussian Delta-NLL/BIC falsifiable discriminating-experiment test matrix across Modules 1B-3C and Wave F/G summaries",
    )
    oed_matrix_bench.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked examples/, config/observations/, and config/colab_studies/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    oed_matrix_bench.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published OED test-matrix bundle",
    )
    rtm_audit_cmd = commands.add_parser(
        "rtm-audit",
        help="Run unified engineering RTM audit (D29): machine-checkable roadmap alignment, 3-tier verification split, programmatic schematic-vs-observability drift detection, and unpriced channel contract",
    )
    rtm_audit_cmd.add_argument(
        "--root",
        type=Path,
        default=Path("."),
        help="Repository root containing tracked config/engineering/rtm_v1.json, config/program/roadmap.json, config/schematics/, and examples/ inputs (default: . = auto-detect package root; pass an explicit path to pin it)",
    )
    rtm_audit_cmd.add_argument(
        "--rtm-config",
        type=Path,
        default=None,
        help="Optional external RTM JSON configuration to audit instead of tracked config/engineering/rtm_v1.json (never auto-read from artifacts/)",
    )
    rtm_audit_cmd.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Exclusive new output directory for the published RTM audit bundle",
    )
    interface = commands.add_parser(
        "habitat-interface",
        help="Map a synthetic site-comparison-style JSON into a dimensionless support-interface summary")
    interface.add_argument("input", type=Path,
                           help="Explicit site-comparison-style interface JSON")
    interface.add_argument("--out", type=Path, required=True)
    stress = commands.add_parser(
        "habitat-stress-matrix",
        help="Audit per-channel synthetic habitat support stress and 1x/4x dimensionless station contention bookkeeping")
    stress.add_argument("input", type=Path,
                        help="Explicit site-comparison-style interface JSON")
    stress.add_argument("--out", type=Path, required=True)
    duty = commands.add_parser(
        "habitat-duty-sweep",
        help="Sweep internal dimensionless station duty-fraction and contention-multiplier bookkeeping")
    duty.add_argument("input", type=Path,
                      help="Explicit site-comparison-style interface JSON")
    duty.add_argument("--out", type=Path, required=True)
    occupancy = commands.add_parser(
        "habitat-occupancy-rollup",
        help="Roll up declared synthetic autonomy/occupancy ledger entries with explicit undeclared markers")
    occupancy.add_argument("input", type=Path,
                           help="Explicit site-comparison-style interface JSON")
    occupancy.add_argument("--out", type=Path, required=True)
    settlement = commands.add_parser(
        "settlement-contribution",
        help="Run the dimensionless settlement perfusion-interface & missing-channel rollup bridge and emit settlement-contribution/1")
    settlement.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-001/scenario.json"),
        help="Vendored settlement-scenario/1 JSON file",
    )
    settlement.add_argument(
        "--occupancy-fixture",
        type=Path,
        default=Path("examples/habitat_occupancy_fixture.json"),
        help="Habitat occupancy fixture JSON file",
    )
    settlement.add_argument(
        "--farm-water-fixture",
        type=Path,
        default=Path("examples/habitat_farm_water_fixture.json"),
        help="Habitat farm-water interface fixture JSON file",
    )
    settlement.add_argument(
        "--out",
        type=Path,
        help="New file path for the canonical settlement-contribution/1 JSON",
    )
    settlement.add_argument(
        "--bundle-out",
        type=Path,
        help="Optional new directory for the full receipt-backed settlement bridge bundle",
    )
    multisite = commands.add_parser(
        "settlement-multisite",
        help="Run the dimensionless 7-site settlement-002 sensitivity matrix and emit settlement-contribution/2",
    )
    multisite.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-002/scenario.json"),
        help="Vendored settlement-scenario/2 JSON file",
    )
    multisite.add_argument(
        "--occupancy-fixture",
        type=Path,
        default=Path("examples/habitat_occupancy_fixture.json"),
        help="Habitat occupancy fixture JSON file",
    )
    multisite.add_argument(
        "--farm-water-fixture",
        type=Path,
        default=Path("examples/habitat_farm_water_fixture.json"),
        help="Habitat farm-water interface fixture JSON file",
    )
    multisite.add_argument(
        "--out",
        type=Path,
        help="New file path for the canonical settlement-contribution/2 JSON",
    )
    multisite.add_argument(
        "--matrix-out",
        type=Path,
        help="New file path for the canonical 7-site dimensionless sensitivity matrix JSON",
    )
    ops003 = commands.add_parser(
        "emit-settlement-003",
        help="Emit the synthetic settlement-003 operations-contribution/1 JSON for neonatal-support-research",
    )
    ops003.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-003/scenario.json"),
        help="Vendored settlement-operations-scenario/1 JSON file",
    )
    ops003.add_argument(
        "--out",
        type=Path,
        default=Path("examples/settlement-003/operations-contribution.json"),
        help="New file path for the canonical operations-contribution/1 JSON",
    )
    ops003.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional repository root for source_ref existence validation",
    )
    ops004 = commands.add_parser(
        "emit-settlement-004",
        help="Emit the synthetic settlement-004 operations-contribution/2 JSON for neonatal-support-research",
    )
    ops004.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-004/scenario.json"),
        help="Vendored settlement-operations-scenario/2 JSON file",
    )
    ops004.add_argument(
        "--out",
        type=Path,
        default=Path("examples/settlement-004/operations-contribution.json"),
        help="New file path for the canonical operations-contribution/2 JSON",
    )
    ops004.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional repository root for source_ref existence validation",
    )
    ops005 = commands.add_parser(
        "emit-settlement-005",
        help="Emit the synthetic settlement-005 operations-contribution/3 JSON for neonatal-support-research",
    )
    ops005.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-005/scenario.json"),
        help="Vendored settlement-operations-scenario/3 JSON file",
    )
    ops005.add_argument(
        "--out",
        type=Path,
        default=Path("examples/settlement-005/operations-contribution.json"),
        help="New file path for the canonical operations-contribution/3 JSON",
    )
    ops005.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional repository root for source_ref existence validation",
    )
    ops006 = commands.add_parser(
        "emit-settlement-006",
        help="Emit the synthetic settlement-006 habitat bus-closure audit and operations-contribution/4 JSON for neonatal-support-research",
    )
    ops006.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-006/scenario.json"),
        help="Vendored settlement-operations-scenario/4 JSON file",
    )
    ops006.add_argument(
        "--bus-closure-input",
        type=Path,
        default=Path("examples/settlement-006/habitat-bus-closure-input.json"),
        help="Vendored 20-scenario synthetic-habitat-support-interface-input/1 bus-closure handoff JSON file",
    )
    ops006.add_argument(
        "--audit-out",
        type=Path,
        default=None,
        help="Optional new file path for canonical dimensionless-habitat-bus-closure-audit/1 JSON",
    )
    ops006.add_argument(
        "--out",
        type=Path,
        default=Path("examples/settlement-006/operations-contribution.json"),
        help="New file path for canonical operations-contribution/4 JSON",
    )
    ops006.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional repository root for source_ref existence validation",
    )
    ops007 = commands.add_parser(
        "emit-settlement-007",
        help="Emit the synthetic settlement-007 transient bus failover-hysteresis audit and operations-contribution/5 JSON for neonatal-support-research",
    )
    ops007.add_argument(
        "--scenario",
        type=Path,
        default=Path("examples/settlement-007/scenario.json"),
        help="Vendored settlement-operations-scenario/5 JSON file",
    )
    ops007.add_argument(
        "--transient-bus-input",
        type=Path,
        default=Path("examples/settlement-007/transient-bus-input.json"),
        help="Vendored 28-scenario synthetic-habitat-support-interface-input/1 Moon/Mars transient bus-switching handoff JSON file",
    )
    ops007.add_argument(
        "--audit-out",
        type=Path,
        default=None,
        help="Optional new file path for canonical dimensionless-transient-bus-failover-hysteresis-audit/1 JSON",
    )
    ops007.add_argument(
        "--out",
        type=Path,
        default=Path("examples/settlement-007/operations-contribution.json"),
        help="New file path for canonical operations-contribution/5 JSON",
    )
    ops007.add_argument(
        "--repo-root",
        type=Path,
        default=None,
        help="Optional repository root for source_ref existence validation",
    )
    args = parser.parse_args(argv)
    try:
        if args.command == "emit-settlement-007":
            result = emit_settlement_007(
                args.scenario,
                args.out,
                transient_bus_input_path=args.transient_bus_input,
                audit_out_path=args.audit_out,
                repo_root=args.repo_root,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "emit-settlement-006":
            result = emit_settlement_006(
                args.scenario,
                args.out,
                bus_closure_input_path=args.bus_closure_input,
                audit_out_path=args.audit_out,
                repo_root=args.repo_root,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "emit-settlement-005":
            result = emit_settlement_005(
                args.scenario,
                args.out,
                repo_root=args.repo_root,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "emit-settlement-004":
            result = emit_settlement_004(
                args.scenario,
                args.out,
                repo_root=args.repo_root,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "emit-settlement-003":
            result = emit_settlement_003(
                args.scenario,
                args.out,
                repo_root=args.repo_root,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "settlement-multisite":
            result = emit_settlement_multisite(
                args.scenario,
                args.occupancy_fixture,
                args.farm_water_fixture,
                out_path=args.out,
                matrix_out=args.matrix_out,
            )
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "settlement-contribution":
            result = emit_settlement_contribution(
                args.scenario,
                args.occupancy_fixture,
                args.farm_water_fixture,
                out_path=args.out,
                bundle_out=args.bundle_out,
            )
            payload = {
                "scenario_id": result["scenario_id"],
                "scenario_sha256": result["scenario_sha256"],
                "contribution_out": result["contribution_out"],
                "contribution_sha256": result["contribution_sha256"],
                "contribution_bytes": result["contribution_bytes"],
                "bundle_out": result["bundle_out"],
                "bundle_kind": result["bundle_kind"],
            }
            print(json.dumps(payload, indent=2))
            return 0
        if args.command == "rerun-bundle":
            report = rerun_bundle(args.bundle, args.out, repo_root=args.root)
            execution = report.get("execution") if isinstance(report.get("execution"), dict) else {}
            payload = {
                "output": str(args.out),
                "reproduction_status": report["reproduction_status"],
                "source_receipt_sha256": report["source_receipt_sha256"],
            }
            if execution.get("outcome"):
                payload["execution_outcome"] = execution["outcome"]
            if execution.get("failure_category"):
                payload["execution_failure_category"] = execution["failure_category"]
            if execution.get("generated_bundle_error"):
                payload["generated_bundle_error"] = execution["generated_bundle_error"]
            print(json.dumps(payload, indent=2))
            return 0 if report["reproduction_status"] == "reproduced_exact" else 1
        if args.command == "verify-bundle":
            if args.receipt_out is None:
                report = verify_bundle(args.bundle, strict=args.strict)
            else:
                report = publish_verification_receipt(
                    args.bundle, args.receipt_out, strict=args.strict)["verification"]
            print(json.dumps(report, indent=2))
            return 0 if report["bytes_verified"] else 1
        if args.command == "desk-status":
            print(json.dumps(desk_status(args.url), indent=2))
            return 0
        if args.command == "evidence-report":
            receipt = evidence_report(args.ledger, args.out)
        elif args.command == "validate-observations":
            receipt = observation_report(args.dataset, args.out, source_root=args.source_root)
        elif args.command == "audit-mouse-length-splits":
            receipt = audit_mouse_length_splits(args.dataset, args.out, workbook_path=args.workbook)
        elif args.command == "validate-phenotypes":
            receipt = phenotype_report(args.dataset, args.out, source_root=args.source_root)
        elif args.command == "audit-hori-source":
            receipt = audit_hori_source(args.workbook, args.out)
        elif args.command == "audit-fattahi-source":
            receipt = audit_fattahi_source(args.workbook, args.out)
        elif args.command == "collection-accounting":
            receipt = collection_accounting(args.config, args.out)
        elif args.command == "audit-roelofsen-source":
            receipt = audit_roelofsen_source(args.supplement, args.out)
        elif args.command == "audit-mathiesen-source":
            receipt = audit_mathiesen_source(args.article, args.workbook, args.table1,
                                              args.success_table, args.s3_table, args.out)
        elif args.command == "audit-guo-source":
            receipt = audit_guo_source(args.workbook, args.out)
        elif args.command == "audit-yolk-sac-source":
            receipt = audit_yolk_sac_source(args.workbook, args.out)
        elif args.command == "audit-boundary-source":
            receipt = audit_boundary_source(args.archive, args.out)
        elif args.command == "audit-crest-linkage":
            receipt = audit_crest_linkage(args.sdrf, args.archive, args.out)
        elif args.command == "transport-identifiability":
            receipt = transport_identifiability(args.config, args.out)
        elif args.command == "growth-scaling-model":
            receipt = growth_scaling(args.config, args.out)
        elif args.command == "growth-mechanics-model":
            receipt = growth_mechanics(args.config, args.out)
        elif args.command == "mechanical-twin-model":
            receipt = mechanical_twin(args.config, args.out)
        elif args.command == "acquisition-spec-model":
            receipt = acquisition_spec(args.config, args.out)
        elif args.command == "platform-requirements-model":
            receipt = platform_requirements(args.config, args.spec, args.out)
        elif args.command == "spatial-delivery-model":
            receipt = spatial_delivery(args.config, args.out)
        elif args.command == "whole-path-twin":
            receipt = whole_path_twin(args.config, args.out)
        elif args.command == "reciprocal-twin-model":
            receipt = reciprocal_twin(args.config, args.out)
        elif args.command == "sensor-failover-model":
            receipt = sensor_failover(args.config, args.out)
        elif args.command == "common-cause-fault-model":
            receipt = common_cause_fault(args.config, args.out)
        elif args.command == "benchmark-fault-detectors":
            receipt = benchmark_fault_detectors(
                args.config,
                args.out,
                replicates=args.replicates,
                calibrate_thresholds=args.calibrate_thresholds,
                compare_actuator_thresholds=args.compare_actuator_thresholds,
            )
        elif args.command == "benchmark-alarm-persistence":
            receipt = benchmark_alarm_persistence(
                args.config,
                args.out,
                replicates=args.replicates,
            )
        elif args.command == "visualize-twin":
            receipt = publish_visualization(args.bundle, args.out)
        elif args.command == "identifiability-report":
            receipt = analyze(args.config, args.trajectory, args.out)
        elif args.command == "design-sweep":
            receipt = sweep(args.config, args.out, replicates=args.replicates)
        elif args.command == "transport-model":
            receipt = simulate_transport(args.config, args.out)
        elif args.command == "mechanics-model":
            receipt = simulate_mechanics(args.config, args.out)
        elif args.command == "verify-transport":
            receipt = verify_transport_accuracy(args.config, args.out)
        elif args.command == "verify-mechanics":
            receipt = verify_mechanics_accuracy(args.config, args.out)
        elif args.command == "verify-transport-matrix":
            receipt = verify_transport_matrix(args.config, args.out)
        elif args.command == "multi-unit-contention-model":
            receipt = run_multi_unit_contention(args.config, args.out)
        elif args.command == "transition-demand-model":
            receipt = transition_demand(args.config, args.out)
        elif args.command == "station-observability-model":
            receipt = station_observability(args.config, args.out)
        elif args.command == "cue-divergence-model":
            receipt = cue_divergence(args.config, args.out)
        elif args.command == "audit-kosaka-source":
            receipt = audit_kosaka_source(args.source, args.out)
        elif args.command == "audit-minns-source":
            receipt = audit_minns_source(args.source, args.out)
        elif args.command == "audit-machrafi-source":
            receipt = audit_machrafi_source(args.xml, args.workbook, args.out)
        elif args.command == "audit-loza-source":
            receipt = audit_loza_source(args.source, args.out)
        elif args.command == "audit-castaldi-source":
            receipt = audit_castaldi_source(args.source, args.out)
        elif args.command == "audit-schoenmakers-source":
            receipt = audit_schoenmakers_source(args.source, args.out)
        elif args.command == "audit-bryant-source":
            receipt = audit_bryant_source(args.source, args.out)
        elif args.command == "audit-baldauf-source":
            receipt = audit_baldauf_source(args.source, args.out)
        elif args.command == "audit-canga-source":
            receipt = audit_canga_source(args.source, args.out)
        elif args.command == "audit-hoyos-banchon-source":
            receipt = audit_hoyos_banchon_source(args.source, args.out)
        elif args.command == "audit-naseh-source":
            receipt = audit_naseh_source(args.source, args.out)
        elif args.command == "audit-cao-source":
            receipt = audit_cao_source(args.source, args.out)
        elif args.command == "audit-jernej-source":
            receipt = audit_jernej_source(args.source, args.out)
        elif args.command == "audit-binder-source":
            receipt = audit_binder_source(args.source, args.out)
        elif args.command == "audit-wu-source":
            receipt = audit_wu_source(args.source, args.out)
        elif args.command == "audit-heyer-2024-source":
            receipt = audit_heyer_2024_source(args.source, args.out)
        elif args.command == "audit-heyer-2025-source":
            receipt = audit_heyer_2025_source(args.source, args.out)
        elif args.command == "audit-nanog-embryo-source":
            receipt = audit_nanog_embryo_source(args.xml, args.moesm9, args.moesm10, args.moesm16, args.out)
        elif args.command == "audit-bioprinted-trophoblast-source":
            receipt = audit_bioprinted_trophoblast_source(args.xml, args.workbook, args.out)
        elif args.command == "audit-cohen-source":
            receipt = audit_cohen_source(
                args.source, args.out, soft_path=args.soft, ena_path=args.ena, counts_path=args.counts
            )
        elif args.command == "audit-villanueva-source":
            receipt = audit_villanueva_source(
                args.source, args.out, s2_path=args.s2, roberts_xlsx_path=args.roberts_xlsx
            )
        elif args.command == "audit-morrison-source":
            receipt = audit_morrison_source(args.source, args.out)
        elif args.command == "audit-heyer-2026-source":
            receipt = audit_heyer_2026_source(args.source, args.out)
        elif args.command == "audit-erlich-source":
            receipt = audit_erlich_source(
                args.source,
                args.out,
                vasculature_stl=args.vasculature_stl,
                villi_stl=args.villi_stl,
            )
        elif args.command == "audit-charest-pekeski-source":
            receipt = audit_charest_pekeski_source(args.source, args.out)
        elif args.command == "audit-de-boer-source":
            receipt = audit_de_boer_source(args.source, args.out)
        elif args.command == "audit-kurimoto-source":
            receipt = audit_kurimoto_source(args.source, args.out)
        elif args.command == "audit-blauvelt-source":
            receipt = audit_blauvelt_source(args.source, args.supplement, args.out)
        elif args.command == "audit-yu-2026-source":
            receipt = audit_yu_2026_source(
                args.xml,
                args.moesm5,
                args.moesm6,
                args.moesm7,
                args.out,
                moesm9_path=args.moesm9,
            )
        elif args.command == "audit-schubert-source":
            receipt = audit_schubert_source(args.source, args.out)
        elif args.command == "mechanical-cue-model":
            receipt = mechanical_cue(args.config, args.out)
        elif args.command == "shunt-redistribution-model":
            receipt = shunt_redistribution(args.config, args.out)
        elif args.command == "ovine-partial-support-model":
            receipt = ovine_partial_support(args.config, args.out)
        elif args.command == "ovine-support-extensions-model":
            receipt = ovine_support_extensions(args.config, args.out)
        elif args.command == "ovine-observability-model":
            receipt = ovine_observability(args.config, args.out)
        elif args.command == "ovine-handoff-compatibility-model":
            receipt = ovine_handoff_compatibility(args.config, args.out)
        elif args.command == "measurement-ledger":
            receipt = measurement_ledger(
                platform_dir=args.platform,
                t32_dir=args.t32,
                t33_dir=args.t33,
                t34_dir=args.t34,
                t35_dir=args.t35,
                output=args.out,
            )
        elif args.command == "dimensional-measurement-ledger":
            receipt = dimensional_measurement_ledger(
                t36_dir=args.t36,
                t37_dir=args.t37,
                t38_dir=args.t38,
                t39_dir=args.t39,
                output=args.out,
            )
        elif args.command == "audit-inventory":
            receipt = audit_inventory(args.root, args.out)
        elif args.command == "placental-transport-benchmark":
            receipt = placental_transport_benchmark(args.root, args.out, mathiesen_csv=args.mathiesen)
        elif args.command == "niche-relaxation-benchmark":
            receipt = niche_relaxation_benchmark(
                args.out,
                guo_profile_csv=args.guo_profile,
                repo_root=args.root,
            )
        elif args.command == "avascular-diffusion-benchmark":
            receipt = avascular_diffusion_benchmark(
                args.root, args.out, bondarenko_dims_csv=args.bondarenko_dims
            )
        elif args.command == "carbon-partitioning-benchmark":
            receipt = carbon_partitioning_benchmark(
                args.out,
                repo_root=args.root,
                solmonson_fig2_xlsx=args.solmonson_fig2,
                solmonson_edfig5_xlsx=args.solmonson_edfig5,
            )
        elif args.command == "ap-oxygenator-benchmark":
            receipt = ap_oxygenator_benchmark(
                args.root,
                args.out,
                hoyos_xml=args.hoyos_xml,
                blauvelt_xml=args.blauvelt_xml,
                blauvelt_docx=args.blauvelt_docx,
                schubert_xml=args.schubert_xml,
                heyer2025_xml=args.heyer2025_xml,
                heyer2026_xml=args.heyer2026_xml,
            )
        elif args.command == "causal-state-estimation-benchmark":
            receipt = causal_state_estimation_benchmark(
                args.root,
                args.out,
                mathiesen_csv=args.mathiesen,
                villanueva_s2_csv=args.villanueva_s2,
            )
        elif args.command == "closed-loop-ap-control-benchmark":
            receipt = closed_loop_ap_control_benchmark(
                args.root,
                args.out,
                scenario_config_path=args.scenario_config,
                cao_xml_path=args.cao_xml,
                castaldi_xml_path=args.castaldi_xml,
                kosaka_xml_path=args.kosaka_xml,
                charest_xml_path=args.charest_xml,
            )
        elif args.command == "benchtop-mcl-audit":
            receipt = benchtop_mcl_audit(
                args.root,
                args.out,
                mcl_csv=args.mcl_csv,
                calibration_json=args.calibration_json,
                rig_config_json=args.rig_config,
            )
        elif args.command == "vascular-onset-benchmark":
            receipt = vascular_onset_benchmark(args.root, args.out)
        elif args.command == "oed-test-matrix-benchmark":
            receipt = oed_test_matrix_benchmark(args.root, args.out)
        elif args.command == "rtm-audit":
            receipt = rtm_audit(
                args.root,
                args.out,
                rtm_config_path=args.rtm_config,
            )
        elif args.command == "habitat-interface":
            receipt = habitat_interface(args.input, args.out)
        elif args.command == "habitat-stress-matrix":
            receipt = habitat_stress_matrix(args.input, args.out)
        elif args.command == "habitat-duty-sweep":
            receipt = habitat_duty_sweep(args.input, args.out)
        elif args.command == "habitat-occupancy-rollup":
            receipt = habitat_occupancy_rollup(args.input, args.out)
        else:
            receipt = simulate(args.config, args.out)
    except MemoryError:
        parser.exit(
            2,
            "error: out of memory while building bundle; input may exceed the bounded "
            "OOXML limits (clean exit, no partial traceback)\n",
        )
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
    print(json.dumps({"output": str(args.out), "bundle_kind": receipt["bundle_kind"],
                      "input_sha256": receipt["input_sha256"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
