"""Offline forensic source-cell & optional Figshare binary-STL audit for Erlich et al. (2019, PMC6469945).

Extracts all 25 literal cells across Table 1 (5 thead + 20 tbody) from the
locally pinned NCBI EFetch JATS XML of the human term placental terminal-villus
microvascular transport study (Science Advances 2019;5(4):eaav6326; DOI
10.1126/sciadv.aav6326; PMID 31001587; PMC6469945; CC BY 4.0), with optional
byte-pinned pure-stdlib verification of Figshare 10.6084/m9.figshare.7016303.v2
binary STL meshes (Specimen1_Vasculature.stl and Specimen1_Villi.stl).

Raw third-party XML and STL files remain strictly inside gitignored
``artifacts/`` and are never redistributed in Git.
"""
from __future__ import annotations

import math
import struct
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "erlich-2019-placental-microct-2026-12-08", "PMC6469945.efetch.xml")
)
SOURCE_SHA256 = "9d685cbbafaede0abbb51a06033c018d69e21870bfb15e889ccc6771ed0c20ef"
SOURCE_BYTES = 112_012
MAX_XML_BYTES = 2_000_000

VASCULATURE_STL_PATH = str(
    PurePosixPath("artifacts", "erlich-2019-placental-microct-2026-12-08", "Specimen1_Vasculature.stl")
)
VASCULATURE_STL_SHA256 = "378b1af68bbd581bd209f8c42d32d83856533ca946c9131bff2dbaf0af908d12"
VASCULATURE_STL_BYTES = 7_587_784

VILLI_STL_PATH = str(
    PurePosixPath("artifacts", "erlich-2019-placental-microct-2026-12-08", "Specimen1_Villi.stl")
)
VILLI_STL_SHA256 = "8f6b5c7bdcd686982a3aa834645d2c5efb1e3e8201b219c79a23a6acede71092"
VILLI_STL_BYTES = 1_847_784
MAX_STL_BYTES = 16_000_000

ARTICLE_URL = "https://doi.org/10.1126/sciadv.aav6326"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC6469945&retmode=xml"
FIGSHARE_URL = "https://doi.org/10.6084/m9.figshare.7016303.v2"
LICENSE_NOTE = (
    "CC BY 4.0 article and Figshare v2 deposit; raw XML and optional binary STLs verified locally without Git redistribution"
)

CITATION = (
    "Erlich A, Pearce P, Plitman Mayo R, Jensen OE, Chernyavsky IL. "
    "Physical and geometric determinants of transport in fetoplacental microvascular networks. "
    "Science Advances. 2019;5(4):eaav6326. DOI 10.1126/sciadv.aav6326; PMID 31001587; PMC6469945."
)

LIMITS = [
    "All four imaged terminal-villus specimens come from two peripheral lobules of a single normal term human placenta delivered by cesarean section (n = 1 placenta pseudoreplication; confocal laser scanning microscopy, not micro-CT or mid-gestation/periviable tissue).",
    "Fetoplacental fixation pressure is confounded with specimen identity: Specimens 1-2 were fixed at 100 mmHg (R/eta = 7.4 and 3.5 x 10^7 mm^-3) whereas Specimens 3-4 were fixed at 30 mmHg (R/eta = 27.9 and 28.0 x 10^7 mm^-3; 8.00x max/min resistance ratio).",
    "Table 1 published 1-decimal ratios L/Lc diverge from recomputed L/Lc for Specimen 2 (11.4 / 1.8 = 6.3333 vs published 6.5, diff -0.1667) and Specimen 4 (17.9 / 2.3 = 7.7826 vs published 7.7, diff +0.0826), reflecting rounding of unprinted higher-precision inputs.",
    "Solute transport values are purely computational finite-element/network solutions of linearized advection-diffusion with constant viscosity and fixed boundary concentration, not direct in vivo or ex vivo oxygen-transfer measurements.",
    "Optional Figshare v2 binary STL audit covers Specimen 1 only (Specimens 2-4 are archived only as proprietary COMSOL .mph files); Specimen1_Vasculature.stl carries 6 zero-area degenerate triangles among 151,754 facets.",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _read_pinned_file(path: Path, *, label: str, expected_bytes: int, expected_sha256: str, limit: int) -> bytes:
    if not path.exists():
        raise InputError(f"{label} does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"{label} must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"{label} is not a regular file: {path}")
    size = path.stat().st_size
    if size > limit:
        raise InputError(f"{label} exceeds {limit} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != expected_bytes or digest != expected_sha256:
        raise InputError(
            f"{label} does not match pinned revision "
            f"(expected {expected_bytes} bytes / {expected_sha256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def _inspect_binary_stl(raw: bytes, *, label: str) -> dict:
    """Parse binary STL facets purely with stdlib struct.iter_unpack('<12fH', ...)."""
    if len(raw) < 84:
        raise InputError(f"{label} is shorter than the 84-byte binary STL header")
    if len(raw) > MAX_STL_BYTES:
        raise InputError(f"{label} exceeds {MAX_STL_BYTES} bytes: {len(raw)}")
    header = raw[:80].rstrip(b"\x00").decode("ascii", errors="replace").strip()
    (facet_count,) = struct.unpack_from("<I", raw, 80)
    if facet_count == 0:
        raise InputError(f"{label} binary STL must contain at least one facet")
    expected_len = 84 + 50 * facet_count
    if len(raw) != expected_len:
        raise InputError(
            f"{label} binary STL byte length mismatch: expected {expected_len} for {facet_count} facets, got {len(raw)}"
        )
    unique_vertices: set[tuple[float, float, float]] = set()
    zero_area_facets = 0
    total_area = 0.0
    signed_volume = 0.0
    bbox_min = [math.inf, math.inf, math.inf]
    bbox_max = [-math.inf, -math.inf, -math.inf]

    for record in struct.iter_unpack("<12fH", raw[84:]):
        if not all(math.isfinite(val) for val in record[:12]):
            raise InputError(f"{label} binary STL contains nonfinite float32 values")
        v1 = record[3:6]
        v2 = record[6:9]
        v3 = record[9:12]
        unique_vertices.add(v1)
        unique_vertices.add(v2)
        unique_vertices.add(v3)
        for v in (v1, v2, v3):
            for idx in range(3):
                if v[idx] < bbox_min[idx]:
                    bbox_min[idx] = v[idx]
                if v[idx] > bbox_max[idx]:
                    bbox_max[idx] = v[idx]
        ax, ay, az = v2[0] - v1[0], v2[1] - v1[1], v2[2] - v1[2]
        bx, by, bz = v3[0] - v1[0], v3[1] - v1[1], v3[2] - v1[2]
        cx = ay * bz - az * by
        cy = az * bx - ax * bz
        cz = ax * by - ay * bx
        area = 0.5 * math.sqrt(cx * cx + cy * cy + cz * cz)
        if area == 0.0:
            zero_area_facets += 1
        total_area += area
        signed_volume += (
            v1[0] * (v2[1] * v3[2] - v2[2] * v3[1])
            + v1[1] * (v2[2] * v3[0] - v2[0] * v3[2])
            + v1[2] * (v2[0] * v3[1] - v2[1] * v3[0])
        ) / 6.0

    if not math.isfinite(total_area) or not math.isfinite(signed_volume):
        raise InputError(f"{label} binary STL geometry overflowed to nonfinite values")
    return {
        "header": header,
        "facet_count": facet_count,
        "unique_vertex_count": len(unique_vertices),
        "zero_area_degenerate_facets": zero_area_facets,
        "surface_area_raw_units2": round(total_area, 4),
        "signed_volume_raw_units3": round(signed_volume, 4),
        "bbox_span_raw_units": [round(bbox_max[i] - bbox_min[i], 4) for i in range(3)],
    }


def _audit_figshare_stls(vasculature_stl: Path, villi_stl: Path) -> dict:
    vasc_raw = _read_pinned_file(
        vasculature_stl,
        label="Erlich 2019 Specimen1_Vasculature.stl",
        expected_bytes=VASCULATURE_STL_BYTES,
        expected_sha256=VASCULATURE_STL_SHA256,
        limit=MAX_STL_BYTES,
    )
    villi_raw = _read_pinned_file(
        villi_stl,
        label="Erlich 2019 Specimen1_Villi.stl",
        expected_bytes=VILLI_STL_BYTES,
        expected_sha256=VILLI_STL_SHA256,
        limit=MAX_STL_BYTES,
    )
    vasc_stats = _inspect_binary_stl(vasc_raw, label="Specimen1_Vasculature.stl")
    villi_stats = _inspect_binary_stl(villi_raw, label="Specimen1_Villi.stl")
    if abs(villi_stats["signed_volume_raw_units3"]) == 0.0:
        raise InputError("Specimen1_Villi.stl has zero signed volume")
    vol_fraction = round(
        abs(vasc_stats["signed_volume_raw_units3"]) / abs(villi_stats["signed_volume_raw_units3"]),
        6,
    )
    return {
        "status": "verified",
        "figshare_doi": "10.6084/m9.figshare.7016303.v2",
        "vasculature_stl": {
            "filename": "Specimen1_Vasculature.stl",
            "sha256": VASCULATURE_STL_SHA256,
            "size_bytes": len(vasc_raw),
            **vasc_stats,
        },
        "villi_stl": {
            "filename": "Specimen1_Villi.stl",
            "sha256": VILLI_STL_SHA256,
            "size_bytes": len(villi_raw),
            **villi_stats,
        },
        "specimen1_vascular_volume_fraction": vol_fraction,
    }


def audit_erlich_source(
    source_xml: Path,
    out_dir: Path,
    *,
    vasculature_stl: Path | None = None,
    villi_stl: Path | None = None,
) -> dict:
    """Audit pinned PMC6469945 JATS XML (+ optional Figshare binary STLs) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    opt_paths = (vasculature_stl, villi_stl)
    if any(p is not None for p in opt_paths) and not all(p is not None for p in opt_paths):
        raise InputError("Optional Figshare STL verification requires --vasculature-stl and --villi-stl together")

    raw = _read_pinned_file(
        Path(source_xml),
        label="Erlich 2019 source XML",
        expected_bytes=SOURCE_BYTES,
        expected_sha256=SOURCE_SHA256,
        limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC6469945 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (id=T1) missing from PMC6469945 XML")

    head = [[_text(c) for c in tr] for tr in tw1.findall(".//thead/tr")]
    body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]
    all_cells: list[dict] = []
    for section, rows in (("thead", head), ("tbody", body)):
        for r_idx, row in enumerate(rows, start=1):
            for c_idx, val in enumerate(row, start=1):
                all_cells.append({
                    "table_id": "T1",
                    "table_label": "Table 1",
                    "section": section,
                    "row_index": r_idx,
                    "col_index": c_idx,
                    "value": val,
                })

    nh = sum(len(r) for r in head)
    nb = sum(len(r) for r in body)
    total_cells = len(all_cells)
    if (nh, nb, total_cells) != (5, 20, 25):
        raise InputError(f"Unexpected PMC6469945 Table 1 layout: {(nh, nb, total_cells)}")

    specimens = head[0][1:]
    r_eta = [float(x) for x in body[0][1:]]
    l_diff = [float(x) for x in body[1][1:]]
    l_cap = [float(x) for x in body[2][1:]]
    ratio_reported = [float(x) for x in body[3][1:]]
    if len(specimens) != 4:
        raise InputError(f"Expected 4 specimens in Table 1, got {len(specimens)}")

    ratio_checks = []
    for spec, r_val, l_val, lc_val, rep_r in zip(specimens, r_eta, l_diff, l_cap, ratio_reported):
        recomputed = l_val / lc_val
        diff = round(recomputed - rep_r, 4)
        ratio_checks.append({
            "specimen": int(spec),
            "r_over_eta_1e7_mm_neg3": r_val,
            "L_mm": l_val,
            "Lc_mm": lc_val,
            "reported_L_over_Lc": rep_r,
            "recomputed_L_over_Lc": round(recomputed, 4),
            "ratio_diff": diff,
            "fixation_pressure_mmHg": 100 if int(spec) in (1, 2) else 30,
        })

    r_max_min_ratio = round(max(r_eta) / min(r_eta), 4)
    high_p_mean_r = round(sum(r_eta[:2]) / 2.0, 4)
    low_p_mean_r = round(sum(r_eta[2:]) / 2.0, 4)
    low_vs_high_p_ratio = round(low_p_mean_r / high_p_mean_r, 4)

    full_text = _text(root)
    confocal_confirmed = "confocal laser scanning microscopy" in full_text
    single_placenta_confirmed = "two different peripherial lobules of a normal human placenta delivered by cesarean section at term" in full_text
    fixation_pressure_confounded = "specimens 1 and 2 at 100 mmHg, specimens 3 and 4 at 30 mmHg" in full_text
    peripherial_typo_present = "peripherial lobules" in full_text

    stl_result = (
        _audit_figshare_stls(Path(vasculature_stl), Path(villi_stl))
        if vasculature_stl is not None and villi_stl is not None
        else {"status": "not_supplied"}
    )

    forensic_checks = [
        {
            "check_id": "single_term_placenta_confocal_not_microct",
            "status": "single_donor_term_confocal",
            "detail": (
                f"XML confirms imaging is confocal laser scanning microscopy (present={confocal_confirmed}) "
                f"from two peripheral lobules of a single term cesarean human placenta (present={single_placenta_confirmed}; "
                f"spelling typo 'peripherial lobules' present={peripherial_typo_present}), not multi-donor or mid-gestation micro-CT."
            ),
        },
        {
            "check_id": "fixation_pressure_confounding_8x_resistance_jump",
            "status": "confounded_by_fixation_pressure",
            "detail": (
                f"XML explicitly states Specimens 1-2 were fixed at 100 mmHg and Specimens 3-4 at 30 mmHg "
                f"(present={fixation_pressure_confounded}); viscous resistance R/eta jumps {low_vs_high_p_ratio:.2f}x "
                f"in mean ({high_p_mean_r} vs {low_p_mean_r} x10^7 mm^-3) and {r_max_min_ratio:.2f}x max/min (28.0 vs 3.5)."
            ),
        },
        {
            "check_id": "table1_rounded_L_over_Lc_ratio_discrepancies",
            "status": "rounding_discrepancy_detected",
            "detail": (
                f"Recomputing L/Lc from published 1-decimal table values yields Specimen 2 = {ratio_checks[1]['recomputed_L_over_Lc']:.4f} "
                f"vs published {ratio_checks[1]['reported_L_over_Lc']} (diff {ratio_checks[1]['ratio_diff']:+.4f}) and Specimen 4 = "
                f"{ratio_checks[3]['recomputed_L_over_Lc']:.4f} vs published {ratio_checks[3]['reported_L_over_Lc']} "
                f"(diff {ratio_checks[3]['ratio_diff']:+.4f})."
            ),
        },
    ]
    if stl_result["status"] == "verified":
        vasc = stl_result["vasculature_stl"]
        vil = stl_result["villi_stl"]
        forensic_checks.append({
            "check_id": "figshare_stl_mesh_topology_and_degenerate_facets",
            "status": "verified_with_6_degenerate_vasculature_facets",
            "detail": (
                f"Figshare v2 Specimen1_Vasculature.stl has {vasc['facet_count']:,} facets, {vasc['unique_vertex_count']:,} "
                f"unique vertices, and {vasc['zero_area_degenerate_facets']} zero-area degenerate triangles; "
                f"Specimen1_Villi.stl has {vil['facet_count']:,} facets, {vil['unique_vertex_count']:,} unique vertices, "
                f"and {vil['zero_area_degenerate_facets']} degenerate triangles; raw vascular/villous volume fraction = "
                f"{stl_result['specimen1_vascular_volume_fraction']:.6f}."
            ),
        })

    art_id = "erlich2019-pmc6469945-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = []
    for item in ratio_checks:
        sid = item["specimen"]
        fp = item["fixation_pressure_mmHg"]
        for endpoint, value, unit, role in (
            ("scaled_viscous_resistance_R_over_eta", item["r_over_eta_1e7_mm_neg3"], "1e7_mm^-3", "morphology"),
            ("diffusive_length_scale_L", item["L_mm"], "mm", "morphology"),
            ("total_capillary_centerline_length_Lc", item["Lc_mm"], "mm", "morphology"),
        ):
            observations.append({
                "schema_version": 1,
                "record_id": f"erlich2019.spec{sid}.{endpoint.lower()}",
                "evidence_status": "measured",
                "species": "human",
                "stage_track": "implantation_and_placentation",
                "developmental_interval": {
                    "label": "Normal term human cesarean placenta (fixed ex vivo)",
                    "time_unit": "weeks_gestation",
                    "start": 38.0,
                    "end": 40.0,
                    "stage_source_artifact_id": art_id,
                },
                "model_system": {
                    "kind": "tissue_construct",
                    "label": f"Fixed term human placental terminal villus Specimen {sid} (confocal microscopy, {fp} mmHg fixation)",
                    "laboratory_id": "University of Manchester / MIT / University of Cambridge",
                },
                "assay": {
                    "name": "Erlich 2019 Table 1 confocal-segmented 3D villous network geometry",
                    "endpoint": endpoint,
                    "unit": unit,
                    "measurement_role": role,
                },
                "independent_unit": {
                    "kind": "sample_pool",
                    "id": f"erlich2019:specimen_{sid}",
                    "parent_id": "erlich2019:term_placenta_1",
                    "hierarchy_note": f"Terminal villus Specimen {sid} from 1 of 2 peripheral lobules of a single term human placenta (fixation {fp} mmHg).",
                },
                "observation": {
                    "value": value,
                    "measurement_time": 39.0,
                    "measurement_time_unit": "weeks_gestation",
                    "comparator_id": None,
                    "replicate_role": "technical",
                },
                "source": {"artifact_id": art_id, **base_src},
                "source_locator": f"Table 1, Specimen {sid}",
                "limitations": [
                    f"Single term cesarean human placenta (n = 1 donor); fixed at {fp} mmHg; computational geometry only."
                ],
            })

    cohort_coverage = [
        {
            "coverage_id": "erlich2019.cov.specimens_4_from_1_placenta",
            "source_artifact_id": art_id,
            "reported_group_label": "Four imaged terminal-villus specimens across two fixation pressures",
            "group_label_status": "reported",
            "counted_entity_kind": "imaging_subsample",
            "counted_entity_label": "terminal-villus confocal subsamples",
            "endpoint_label": "3D network geometric extraction & Figshare STL export availability",
            "population_frame": "4 terminal-villus subsamples taken from 2 peripheral lobules of 1 normal term human placenta (2 fixed at 100 mmHg, 2 at 30 mmHg).",
            "measurement_window": "Ex vivo term cesarean delivery fixation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": 4,
                "value_status": "reported",
                "reported_label": "4 network specimens in Table 1",
                "source_locator": "Table 1 & Materials and Methods",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "All 4 specimens were analyzed in Table 1 (Specimens 1-2 at 100 mmHg; Specimens 3-4 at 30 mmHg); only Specimen 1 has open STL meshes in Figshare v2.",
            "selection_definition_source_locator": "Table 1 & Materials and Methods",
            "selection_statements": [
                {
                    "text": "The specimens were taken from two different peripherial lobules of a normal human placenta delivered by cesarean section at term... specimens 1 and 2 at 100 mmHg, specimens 3 and 4 at 30 mmHg.",
                    "source_locator": "Materials and Methods",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": 4,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "4 terminal-villus specimens tabulated in Table 1 (2 at 100 mmHg, 2 at 30 mmHg)",
                    "source_locator": "Table 1",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "erlich-2019-placental-microct-candidate",
        "title": "Erlich et al. (2019, PMC6469945) human placental terminal-villus geometry & transport audit candidate",
        "source_revision": {
            "revision_id": "erlich-2019-pmc6469945-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "peer_reviewed_human_invitro",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [
            {
                "artifact_id": art_id,
                **base_src,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "human",
                    "stage_tracks": ["implantation_and_placentation"],
                    "time_unit": "weeks_gestation",
                    "start": 38.0,
                    "end": 40.0,
                    "source_locator": "Materials and Methods (single normal term human placenta)",
                },
            }
        ],
        "observations": observations,
        "cohort_coverage": cohort_coverage,
        "measurement_pairs": [],
        "transitions": [],
        "limitations": list(LIMITS),
    }
    validate_dataset(dataset)

    report = {
        "schema_version": 1,
        "source_id": "erlich_2019_pmc6469945",
        "doi": "10.1126/sciadv.aav6326",
        "pmid": "31001587",
        "pmcid": "PMC6469945",
        "figshare_doi": "10.6084/m9.figshare.7016303.v2",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "T1": {"thead": nh, "tbody": nb, "total": total_cells},
            "thead_total": nh,
            "tbody_total": nb,
            "total": total_cells,
        },
        "recomputed_checks": {
            "n_specimens": len(ratio_checks),
            "n_placentas": 1,
            "confocal_microscopy_confirmed": confocal_confirmed,
            "single_placenta_confirmed": single_placenta_confirmed,
            "fixation_pressure_confounded": fixation_pressure_confounded,
            "peripherial_typo_present": peripherial_typo_present,
            "r_over_eta_max_min_ratio": r_max_min_ratio,
            "low_vs_high_fixation_pressure_r_ratio": low_vs_high_p_ratio,
            "specimen_ratio_checks": ratio_checks,
            "figshare_stl_audit": stl_result,
        },
        "observation_count": len(observations),
        "cohort_coverage_count": len(cohort_coverage),
        "forensic_checks": forensic_checks,
        "human_review_status": "pending",
        "evidence_md_promoted": False,
        "model_calibration_performed": False,
        "limits": list(LIMITS),
    }

    lines = [
        "# Erlich et al. (2019, PMC6469945) offline forensic source & binary-STL audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** ({nb} tbody + {nh} thead), "
        f"{len(observations)} specimen geometry observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
        f"Optional Figshare v2 binary STL audit status: `{stl_result['status']}`.",
        "",
        f"## Programmatic forensic checks ({len(forensic_checks)} catches)",
        "",
    ]
    for item in forensic_checks:
        lines.append(f"- **{item['check_id']}** (`{item['status']}`): {item['detail']}")
    lines.extend(["", "## Limits", ""])
    lines.extend(f"- {item}" for item in LIMITS)

    metadata = {
        "source_sha256": SOURCE_SHA256,
        "source_review_status": "candidate",
        "n_endpoints": total_cells,
        "n_reported_unit_ids": len(ratio_checks),
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": json_bytes({
            "source_path": SOURCE_PATH,
            "source_url": SOURCE_URL,
            "article_url": ARTICLE_URL,
            "figshare_url": FIGSHARE_URL,
            "license": LICENSE_NOTE,
            "sha256": SOURCE_SHA256,
            "size_bytes": len(raw),
            "external_source_required": True,
            "optional_figshare_stls": stl_result["status"],
        }),
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "erlich_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-erlich-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC6469945 JATS XML (and optional Figshare v2 STLs; not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
