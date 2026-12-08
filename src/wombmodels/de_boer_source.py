"""Offline forensic source-cell audit for de Boer et al. (2025, PMC12411662).

Extracts all 164 literal cells across Table 1 (53 cells: 2 thead + 51 tbody),
Table 2 (88 cells: 2 thead + 86 tbody), and Table 3 (23 cells: 2 thead + 21
tbody) from the locally pinned NCBI EFetch JATS XML of the Dutch TINY-3
qualitative stakeholder study on first-in-human Artificial Amnion and Placenta
Technology (AAPT) trial design (BJOG 2025;132(11):1574-1583; DOI
10.1111/1471-0528.18189; PMID 40302112; PMC12411662; CC BY 4.0).

Raw third-party XML files remain strictly inside gitignored ``artifacts/`` and
are never redistributed in Git.
"""
from __future__ import annotations

from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath("artifacts", "de-boer-2025-human-perinatal-ap-2026-12-08", "PMC12411662.efetch.xml")
)
SOURCE_SHA256 = "cb2a6ddec7abdf51c13cafda5ffa364e0f5009bb77bc51ae893291a3b4968cfb"
SOURCE_BYTES = 100_288
MAX_XML_BYTES = 2_000_000

ARTICLE_URL = "https://doi.org/10.1111/1471-0528.18189"
SOURCE_URL = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=PMC12411662&retmode=xml"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw XML verified locally without Git redistribution"
)

CITATION = (
    "de Boer A, Krom A, Kalaai R, de Vries M, Hogeveen M, Obermann-Borst SA, Vermeulen M, "
    "van der Hout-van der Jagt MB, van Haren JS, Andriessen P, de Vries MC, Geurtzen R, Verweij EJT. "
    "Stakeholder Perspectives on the Design of First-In-Human Trials for Artificial Amnion and Placenta Technology: "
    "A Qualitative Study. BJOG. 2025;132(11):1574-1583. DOI 10.1111/1471-0528.18189; PMID 40302112; PMC12411662."
)

LIMITS = [
    "Qualitative Dutch single-country interview study (TINY-3 / AquaWomb context) with zero preclinical, physiological, or clinical efficacy measurements for artificial placenta technology.",
    "Abstract vs Methods & Table 2 parent-count contradiction: Abstract reports 'Fifteen parents ... were interviewed', whereas Methods reports 13 focus-group parents + 5 individual-interview parents (= 18) and Table 2 prints 'Total parents interviewed = 18' (12 individuals + 3 couples = 15 parent units = 18 individual parents).",
    "Table 2 footnote 'a' contains a double arithmetic contradiction (and missing-space typo 'birthincludes'): it explains 17 cases as 'two couples/individual parents experiencing more than two ... births and 15 couples/individual parents experiencing one', which contradicts both the 15 parent units (2 + 13 in Table 2) and the 17-case total (2 x >=3 + 15 x 1 >= 21 cases).",
    "Table 2 shifts denominators four times under a single 'Parents | N' header without explicit N labels: N = 18 (modality, age, education), N = 15 (parent units: individual/couple, >1 birth), N = 17 (birth cases: year, GA threatened, birth 24-26 wk, multiple birth, treatment, outcome), and N = 12 (self-reported consequences restricted to surviving cases only).",
    "Stakeholder demographics are strongly skewed: 38/46 (82.6%) HCPs are female and 33/46 (71.7%) are NICU/neonatology vs 11/46 (23.9%) obstetrics/MFM; 7/17 (41.2%) parent cases actually delivered beyond 26+0 wk rather than between 24+0 and 26+0 wk.",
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


def _leading_int(text: str) -> int:
    parts = text.split()
    if not parts:
        raise InputError(f"Expected leading integer cell, got {text!r}")
    try:
        return int(parts[0])
    except ValueError:
        raise InputError(f"Expected leading integer cell, got {text!r}") from None


def audit_de_boer_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC12411662 JATS XML (Tables 1-3, 164 literal cells) offline."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_pinned_file(
        Path(source_xml),
        label="de Boer 2025 source XML",
        expected_bytes=SOURCE_BYTES,
        expected_sha256=SOURCE_SHA256,
        limit=MAX_XML_BYTES,
    )
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12411662 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="bjo18189-tbl-0001"]')
    tw2 = root.find('.//table-wrap[@id="bjo18189-tbl-0002"]')
    tw3 = root.find('.//table-wrap[@id="bjo18189-tbl-0003"]')
    if tw1 is None or tw2 is None or tw3 is None:
        raise InputError("Expected Tables 1-3 missing from PMC12411662 XML")

    all_cells: list[dict] = []
    counts_by_table = {}
    parsed_tables = {}
    for tid, tlabel, tw in (
        ("bjo18189-tbl-0001", "TABLE 1", tw1),
        ("bjo18189-tbl-0002", "TABLE 2", tw2),
        ("bjo18189-tbl-0003", "TABLE 3", tw3),
    ):
        head = [[_text(c) for c in tr] for tr in tw.findall(".//thead/tr")]
        body = [[_text(c) for c in tr] for tr in tw.findall(".//tbody/tr")]
        parsed_tables[tid] = (head, body)
        nh = sum(len(r) for r in head)
        nb = sum(len(r) for r in body)
        counts_by_table[tid] = {"thead": nh, "tbody": nb, "total": nh + nb}
        for section, rows in (("thead", head), ("tbody", body)):
            for r_idx, row in enumerate(rows, start=1):
                for c_idx, val in enumerate(row, start=1):
                    all_cells.append({
                        "table_id": tid,
                        "table_label": tlabel,
                        "section": section,
                        "row_index": r_idx,
                        "col_index": c_idx,
                        "value": val,
                    })

    total_thead = sum(v["thead"] for v in counts_by_table.values())
    total_tbody = sum(v["tbody"] for v in counts_by_table.values())
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (6, 158, 164):
        raise InputError(f"Unexpected PMC12411662 Table 1-3 layout: {(total_thead, total_tbody, total_cells)}")

    # Parse Table 1 (HCPs, N = 46)
    t1_body = parsed_tables["bjo18189-tbl-0001"][1]
    hcp_specialty_sum = sum(_leading_int(r[1]) for r in t1_body[1:9])
    hcp_nicu_neonat_n = sum(_leading_int(r[1]) for r in t1_body[1:4])  # NICU nurse 16 + Neonatologist 12 + NP NICU 5 = 33
    hcp_ob_mfm_n = sum(_leading_int(r[1]) for r in t1_body[4:7])  # MFM 4 + Midwife/PA 4 + OB nurse 3 = 11
    hcp_female_n = _leading_int(t1_body[10][1])
    hcp_male_n = _leading_int(t1_body[11][1])
    hcp_age_sum = sum(_leading_int(r[1]) for r in t1_body[13:18])
    hcp_exp_sum = sum(_leading_int(r[1]) for r in t1_body[19:25])
    hcp_personal_yes = _leading_int(t1_body[26][1])
    hcp_personal_no = _leading_int(t1_body[27][1])
    hcp_n = hcp_female_n + hcp_male_n

    # Parse Table 2 (Parents / Parent units / Cases / Surviving cases)
    t2_body = parsed_tables["bjo18189-tbl-0002"][1]
    fg_mothers = _leading_int(t2_body[1][1])
    fg_fathers = _leading_int(t2_body[2][1])
    indiv_mothers = _leading_int(t2_body[4][1])
    indiv_fathers = _leading_int(t2_body[5][1])
    total_parents_table2 = _leading_int(t2_body[6][1])
    parents_recomputed = fg_mothers + fg_fathers + indiv_mothers + indiv_fathers

    participated_individual = _leading_int(t2_body[8][1])
    participated_couple = _leading_int(t2_body[9][1])
    parent_units_n = participated_individual + participated_couple
    implied_parents_from_units = participated_individual + 2 * participated_couple

    parent_age_sum = sum(_leading_int(r[1]) for r in t2_body[11:15])
    parent_edu_sum = sum(_leading_int(r[1]) for r in t2_body[16:19])
    gt1_birth_yes = _leading_int(t2_body[21][1])
    gt1_birth_no = _leading_int(t2_body[22][1])
    total_cases_table2 = _leading_int(t2_body[23][1])
    year_sum = sum(_leading_int(r[1]) for r in t2_body[25:28])
    ga_threat_sum = sum(_leading_int(r[1]) for r in t2_body[29:34])
    birth_24_26_yes = _leading_int(t2_body[35][1])
    birth_beyond_26 = _leading_int(t2_body[36][1])
    multiple_sum = _leading_int(t2_body[38][1]) + _leading_int(t2_body[39][1])
    treatment_sum = sum(_leading_int(r[1]) for r in t2_body[41:44])
    outcome_survivors = _leading_int(t2_body[45][1])
    outcome_deceased = _leading_int(t2_body[46][1])
    consequences_sum = _leading_int(t2_body[48][1]) + _leading_int(t2_body[49][1])

    abstract_node = root.find(".//abstract")
    t2_foot_node = tw2.find("table-wrap-foot")
    if abstract_node is None or t2_foot_node is None:
        raise InputError("Expected abstract and Table 2 footnote missing from PMC12411662 XML")
    abstract_text = _text(abstract_node)
    t2_foot = _text(t2_foot_node)
    abstract_claims_15_parents = "Fifteen parents who experienced" in abstract_text
    footnote_a_double_error = (
        "more than two (imminent) extremely premature births and 15 couples/individual parents experiencing one"
        in t2_foot
    )
    footnote_a_typo = "birthincludes" in t2_foot
    t3_quote_count = len(parsed_tables["bjo18189-tbl-0003"][1])

    forensic_checks = [
        {
            "check_id": "abstract_15_vs_table2_18_parents_contradiction",
            "status": "sample_count_contradiction",
            "detail": (
                f"Abstract states 'Fifteen parents ... were interviewed' (present={abstract_claims_15_parents}), "
                f"whereas Table 2 prints Total parents interviewed = {total_parents_table2} (recomputed {fg_mothers}+{fg_fathers} focus-group + "
                f"{indiv_mothers}+{indiv_fathers} individual = {parents_recomputed}; 12 individual + 3 couples = {parent_units_n} parent units = {implied_parents_from_units} individual parents)."
            ),
        },
        {
            "check_id": "table2_footnote_a_double_arithmetic_error_and_typo",
            "status": "arithmetic_contradiction_in_footnote",
            "detail": (
                f"Table 2 footnote 'a' explains {total_cases_table2} cases using 'two ... experiencing more than two' plus '15 ... experiencing one' "
                f"(present={footnote_a_double_error}; typo 'birthincludes' present={footnote_a_typo}), contradicting both Table 2's own "
                f"{gt1_birth_yes} Yes + {gt1_birth_no} No = {gt1_birth_yes + gt1_birth_no} parent units and the 17-case total (2x2 + 13x1 = 17, whereas 2x>=3 + 15x1 >= 21)."
            ),
        },
        {
            "check_id": "table2_unlabeled_four_way_denominator_shift",
            "status": "four_denominators_in_one_table",
            "detail": (
                f"Under a single 'Parents | N' header, Table 2 block sums shift across 4 distinct denominators: "
                f"N={parent_age_sum} (age/education={parent_edu_sum}), N={parent_units_n} (parent units), "
                f"N={total_cases_table2} (birth cases: year={year_sum}, GA={ga_threat_sum}, treatment={treatment_sum}, outcome={outcome_survivors}+{outcome_deceased}), "
                f"and N={consequences_sum} (consequences among surviving cases only)."
            ),
        },
        {
            "check_id": "stakeholder_demographic_and_gestational_delivery_skew",
            "status": "skewed_qualitative_sample",
            "detail": (
                f"HCP sample (N={hcp_n}; specialty={hcp_specialty_sum}, age={hcp_age_sum}, exp={hcp_exp_sum}, personal={hcp_personal_yes}+{hcp_personal_no}) "
                f"is {hcp_female_n}/{hcp_n} ({100*hcp_female_n/hcp_n:.1f}%) female and {hcp_nicu_neonat_n}/{hcp_n} ({100*hcp_nicu_neonat_n/hcp_n:.1f}%) NICU/neonatology "
                f"vs {hcp_ob_mfm_n}/{hcp_n} ({100*hcp_ob_mfm_n/hcp_n:.1f}%) obstetrics/MFM; {birth_beyond_26}/{total_cases_table2} ({100*birth_beyond_26/total_cases_table2:.1f}%) "
                f"of parent birth cases actually delivered beyond 26+0 wk; Table 3 records {t3_quote_count} illustrative quotes across 6 themes."
            ),
        },
    ]

    art_id = "deboer2025-pmc12411662-efetch-xml"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-08",
    }

    observations = [
        {
            "schema_version": 1,
            "record_id": "deboer2025.hcp.total_interviewed",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "unspecified",
            "developmental_interval": {
                "label": "Qualitative stakeholder trial-design interviews (24-26 wk AAPT clinical framing)",
                "time_unit": "weeks_gestation",
                "start": 23.0,
                "end": 26.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Dutch perinatal healthcare professional focus groups (6 focus groups, N = 46 HCPs)",
                "laboratory_id": "Leiden University Medical Center / Dutch TINY-3 Consortium",
            },
            "assay": {
                "name": "de Boer 2025 Table 1 HCP qualitative cohort census",
                "endpoint": "healthcare_professionals_interviewed_n",
                "unit": "participants",
                "measurement_role": "other",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "deboer2025:hcp_cohort",
                "parent_id": None,
                "hierarchy_note": "46 perinatal HCPs across 6 focus groups (38 female, 8 male).",
            },
            "observation": {
                "value": float(hcp_n),
                "measurement_time": 24.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 1 (N = 46)",
            "limitations": ["Qualitative stakeholder interview counts only; no clinical or biological AAPT data."],
        },
        {
            "schema_version": 1,
            "record_id": "deboer2025.parents.total_interviewed",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "unspecified",
            "developmental_interval": {
                "label": "Qualitative parent stakeholder interviews (experienced/imminent extreme prematurity)",
                "time_unit": "weeks_gestation",
                "start": 23.0,
                "end": 26.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Dutch experienced parents (2 focus groups n=13 + 5 individual interviews n=5; 18 individuals / 15 parent units)",
                "laboratory_id": "Leiden University Medical Center / Dutch TINY-3 Consortium",
            },
            "assay": {
                "name": "de Boer 2025 Table 2 parent qualitative cohort census",
                "endpoint": "parents_interviewed_individuals_n",
                "unit": "participants",
                "measurement_role": "other",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "deboer2025:parent_cohort",
                "parent_id": None,
                "hierarchy_note": "18 individual parents (12 individual + 3 couples = 15 parent units; Abstract prints 15 parents).",
            },
            "observation": {
                "value": float(total_parents_table2),
                "measurement_time": 24.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 2 (Total parents interviewed = 18)",
            "limitations": ["Abstract states 15 parents while Table 2 and Methods sum to 18 individual parents."],
        },
        {
            "schema_version": 1,
            "record_id": "deboer2025.parents.birth_cases_total",
            "evidence_status": "author_reported_summary",
            "species": "human",
            "stage_track": "unspecified",
            "developmental_interval": {
                "label": "Parent-reported (imminent) extremely premature birth cases (2000-2024)",
                "time_unit": "weeks_gestation",
                "start": 23.0,
                "end": 26.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": "Parent-reported birth cases (10 delivered 24-26 wk, 7 beyond 26 wk; 12 survivor cases, 5 deceased)",
                "laboratory_id": "Leiden University Medical Center / Dutch TINY-3 Consortium",
            },
            "assay": {
                "name": "de Boer 2025 Table 2 reported birth cases",
                "endpoint": "parent_reported_premature_birth_cases_n",
                "unit": "cases",
                "measurement_role": "other",
            },
            "independent_unit": {
                "kind": "sample_pool",
                "id": "deboer2025:parent_cases",
                "parent_id": "deboer2025:parent_cohort",
                "hierarchy_note": "17 birth cases across 15 parent units (12 surviving cases assessed for consequences, 5 deceased).",
            },
            "observation": {
                "value": float(total_cases_table2),
                "measurement_time": 24.0,
                "measurement_time_unit": "weeks_gestation",
                "comparator_id": None,
                "replicate_role": "summary_only",
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": "Table 2 (Total cases = 17)",
            "limitations": ["Footnote 'a' misstates the 17-case decomposition; 7/17 delivered beyond 26+0 wk."],
        },
    ]

    cohort_coverage = [
        {
            "coverage_id": "deboer2025.cov.parent_cases_17_outcome_and_consequences",
            "source_artifact_id": art_id,
            "reported_group_label": "Parent-reported (imminent) extremely premature birth cases in Table 2",
            "group_label_status": "reported",
            "counted_entity_kind": "other",
            "counted_entity_label": "parent-reported extremely premature birth cases",
            "endpoint_label": "Survival outcome and self-reported long-term consequences denominator",
            "population_frame": "17 parent-reported birth cases across 15 parent units (18 individual parents) in the Dutch TINY-3 qualitative study.",
            "measurement_window": "Retrospective parent experiences (2000-2024)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": total_cases_table2,
                "value_status": "reported",
                "reported_label": "17 total cases in Table 2",
                "source_locator": "Table 2 (Total cases = 17a)",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "12 surviving cases (8 no consequences observed + 4 any consequences) and 5 deceased cases (excluded from self-reported consequences block).",
            "selection_definition_source_locator": "Table 2 (Outcome & Self-reported consequences)",
            "selection_statements": [
                {
                    "text": t2_foot,
                    "source_locator": "Table 2 footnotes a-c",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": outcome_survivors,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "12 surviving birth cases (8 no consequences, 4 any consequences)",
                    "source_locator": "Table 2",
                },
                {
                    "category": "not_assessed",
                    "value": outcome_deceased,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "5 deceased birth cases (not in self-reported consequences block)",
                    "source_locator": "Table 2",
                },
            ],
        }
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "de-boer-2025-human-perinatal-ap-candidate",
        "title": "de Boer et al. (2025, PMC12411662) Dutch TINY-3 AAPT trial-design qualitative audit candidate",
        "source_revision": {
            "revision_id": "de-boer-2025-pmc12411662-audit-2026-12-08",
            "citation": CITATION,
            "source_kind": "other",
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
                    "stage_tracks": ["unspecified"],
                    "time_unit": "weeks_gestation",
                    "start": 23.0,
                    "end": 26.0,
                    "source_locator": "Tables 1-3 (qualitative human AAPT trial-design governance study)",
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
        "source_id": "de_boer_2025_pmc12411662",
        "doi": "10.1111/1471-0528.18189",
        "pmid": "40302112",
        "pmcid": "PMC12411662",
        "license": LICENSE_NOTE,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {**counts_by_table, "thead_total": total_thead, "tbody_total": total_tbody, "total": total_cells},
        "recomputed_checks": {
            "hcp_n": hcp_n,
            "hcp_female_n": hcp_female_n,
            "hcp_male_n": hcp_male_n,
            "hcp_nicu_neonat_n": hcp_nicu_neonat_n,
            "hcp_ob_mfm_n": hcp_ob_mfm_n,
            "abstract_claims_15_parents": abstract_claims_15_parents,
            "table2_total_parents_interviewed": total_parents_table2,
            "table2_recomputed_parents_interviewed": parents_recomputed,
            "table2_parent_units_n": parent_units_n,
            "table2_implied_parents_from_units": implied_parents_from_units,
            "table2_total_cases": total_cases_table2,
            "table2_birth_24_26_yes": birth_24_26_yes,
            "table2_birth_beyond_26": birth_beyond_26,
            "table2_outcome_survivors": outcome_survivors,
            "table2_outcome_deceased": outcome_deceased,
            "table2_consequences_sum": consequences_sum,
            "table2_denominator_set": sorted({parent_age_sum, parent_units_n, total_cases_table2, consequences_sum}),
            "footnote_a_double_error": footnote_a_double_error,
            "footnote_a_typo_birthincludes": footnote_a_typo,
            "table3_quote_count": t3_quote_count,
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
        "# de Boer et al. (2025, PMC12411662) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1–3 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} cohort-census observations, and {len(cohort_coverage)} `cohort_coverage` frame.",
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
        "n_reported_unit_ids": hcp_n + total_parents_table2,
        "model_calibration_performed": False,
    }
    files = {
        "input_source_manifest.json": json_bytes({
            "source_path": SOURCE_PATH,
            "source_url": SOURCE_URL,
            "article_url": ARTICLE_URL,
            "license": LICENSE_NOTE,
            "sha256": SOURCE_SHA256,
            "size_bytes": len(raw),
            "external_source_required": True,
        }),
        "candidate_observations.json": json_bytes(dataset),
        "tables_all_cells.csv": csv_bytes(list(all_cells[0]), all_cells),
        "de_boer_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-de-boer-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC12411662 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )
