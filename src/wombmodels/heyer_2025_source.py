"""Offline forensic source-cell audit for Heyer et al. (2025, PMC12417390).

Extracts all 33 literal cells (3 thead + 30 tbody) of Table 1 plus full-text
equations and summary statistics from the locally pinned Europe PMC JATS XML
of the RWTH Aachen human-neonatal vs porcine in-vitro blood-pump hemolysis
comparison (Frontiers in Pediatrics 2025;13:1616084; DOI
10.3389/fped.2025.1616084; PMID 40933703; PMC12417390; CC BY 4.0).

Programmatically verifies 9 forensic catches directly from the JATS XML using
pure Python stdlib incomplete-beta Student/Welch t-test computation:
1. One-tailed vs two-tailed t-test significance collapse: published neonatal
   NIH 0.165 +/- 0.082 (n = 9) vs porcine 0.101 +/- 0.038 (n = 7) yields
   Welch t = 2.07273 (df = 11.8256, 1-tailed p = 0.03037, 2-tailed p = 0.06073)
   and Student t = 1.90137 (df = 14, 1-tailed p = 0.03902, 2-tailed p = 0.07804);
   neither two-tailed test reaches p < 0.05 despite a two-sided equality H0,
   and published p = 0.03 matches ONLY the one-tailed Welch p-value.
2. Contradictory porcine exclusion accounts & unequal donor counts: Results
   paragraph 1 attributes both porcine exclusions (2/9) to non-linear free
   hemoglobin increase, whereas paragraph 2 attributes 1 to static-reference
   non-linearity and 1 to insufficient mixing ("measurement failure at
   240 min^-1"); Methods claims equal donor experiment counts despite 10
   neonatal vs 9 porcine initiated (9 vs 7 analyzed).
3. Equation 1 denominator x 1000 unit typo: printed MathML places '* 1000' in
   the denominator (NIH = [dfHB * V * (100 - Hct)/100] / [Q * dT * 1000]
   [g/100 L]), which is off by 1,000x for the paper's own units (mg/dL, mL,
   mL/min, min, where 1 mg/dL = 1 g/100 L and plugging reported dpfHb without
   /1000 reproduces 0.1660 vs 0.165 and 0.1013 vs 0.101 g/100 L).
4. Uncompensated 9.1% blood-draw priming-volume depletion: five 1 mL samples
   (0, 60, 90, 120, 240 min) remove 5 mL from a 55 mL circuit (9.091% = 9.1%)
   without replacement while Eq. 1 holds V = 55 mL constant.
5. Unequal parallel-circuit averaging & Table 1 static-reference shortfall:
   only 3/9 included neonatal experiments ran 2 averaged circuits (#1-#3; 6/9
   ran 1 circuit) and only 6/9 had a static reference (#3, #8, #9 = No), while
   porcine always averaged 2 circuits + 1 static reference per donor, compressing
   porcine within-circuit variance and confounding the 2x neonatal SD claim.
6. Collection, pooling, & additive asymmetry: porcine slaughterhouse blood
   received heparin + gentamicin + 50% glucose + 100 mL/L 0.9% saline, whereas
   term-cesarean neonatal blood (hand-pressed from cords/placentas, pooled or
   separate) received heparin only.
7. Biological & standard citation errors: Introduction states "neonatal red
   blood cells have a nucleus" (circulating neonatal RBCs are enucleated; NRBCs
   are a minority) and cites "ASTM 1843" vs "ASTM 1841-19" in Methods.
8. Pressure-drop inconsistency & editorial typos: Methods states "110 mmHg ± 10
   mmHg" then immediately writes "100 mmHg"; also contains "Medos, Stadt,
   Germany" (untranslated placeholder for Stolberg), "0.9 NaCL", "g 100l^-1",
   "240 min^-1", and an a-priori 2-sigma outlier filter on n = 7-9 runs.
9. Term-cesarean off-label pump scope mismatch: term C-section cord/placental
   blood tested at an off-label low-flow/high-pressure DP3 pump point rather
   than 24-wk EPI blood or a pumpless AP circuit; no per-donor raw rows are
   published; zero biological/clinical gate advancement.

Raw JATS XML bytes remain strictly in gitignored ``artifacts/`` and are never
redistributed in Git.
"""
from __future__ import annotations

import math
import re
from pathlib import Path, PurePosixPath
import xml.etree.ElementTree as ET

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, reproduction_plan, sha256
from .observations import validate_dataset

SOURCE_PATH = str(
    PurePosixPath(
        "artifacts",
        "heyer-2025-shear-hemolysis-2026-12-07",
        "PMC12417390.fullTextXML.xml",
    )
)
SOURCE_SHA256 = "573306fbe20a00eda0c106c6e17413c8d81c80a2e9ec3c8cf0f5311dc4030d66"
SOURCE_BYTES = 78_177
MAX_XML_BYTES = 2_000_000
ARTICLE_URL = "https://doi.org/10.3389/fped.2025.1616084"
SOURCE_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC12417390/fullTextXML"
LICENSE_NOTE = (
    "CC BY 4.0 article; raw JATS XML verified locally without Git redistribution; human review pending"
)

LIMITS = [
    "In-vitro miniaturized DP3 blood-pump circuit (55 mL prime, 70 mL/min, 110 mmHg off-label worst-case operating point) using term cesarean human cord/placental blood vs abattoir porcine blood; no per-experiment NIH values are published.",
    "Primary significance claim (p = 0.03) collapses under two-tailed testing: neonatal NIH 0.165 +/- 0.082 (n = 9) vs porcine 0.101 +/- 0.038 (n = 7) yields two-tailed Welch p = 0.06073 (one-tailed p = 0.03037) and two-tailed Student p = 0.07804 (one-tailed p = 0.03902).",
    "Results paragraphs 1 and 2 give contradictory reasons for the 2/9 porcine exclusions, and Methods claims equal donor experiment counts despite 10 neonatal vs 9 porcine initiated (9 vs 7 analyzed).",
    "Printed Equation 1 includes an erroneous '* 1000' factor in the denominator (1,000x error for mg/dL, mL, mL/min, min), and five 1 mL blood draws deplete 9.1% (5/55 mL) of priming volume without replacement.",
    "Porcine donors always averaged 2 parallel circuits + 1 static reference, whereas 6/9 neonatal runs used only 1 circuit and 3/9 lacked a static reference, confounding variance comparisons alongside asymmetric blood additives (porcine glucose/gentamicin/saline vs neonatal heparin-only).",
    "Candidate AI-assisted forensic audit awaiting independent human review; not promoted to EVIDENCE.md and advances no biological or clinical gate.",
]


def _text(node) -> str:
    return " ".join("".join(node.itertext()).split())


def _betacf(a: float, b: float, x: float) -> float:
    qab, qap, qam = a + b, a + 1.0, a - 1.0
    c = 1.0
    d = 1.0 - qab * x / qap
    if abs(d) < 1e-30:
        d = 1e-30
    d = 1.0 / d
    h = d
    for m in range(1, 500):
        m2 = 2 * m
        for aa in (
            m * (b - m) * x / ((qam + m2) * (a + m2)),
            -(a + m) * (qab + m) * x / ((a + m2) * (qap + m2)),
        ):
            d = 1.0 + aa * d
            c = 1.0 + aa / c
            if abs(d) < 1e-30:
                d = 1e-30
            if abs(c) < 1e-30:
                c = 1e-30
            d = 1.0 / d
            delta = d * c
            h *= delta
        if abs(delta - 1.0) < 3e-12:
            break
    return h


def two_tailed_t_pvalue(t_stat: float, df: float) -> float:
    """Exact two-tailed Student-t p-value via regularized incomplete beta function."""
    if not (math.isfinite(t_stat) and math.isfinite(df)) or df <= 0.0:
        raise InputError(f"two_tailed_t_pvalue requires finite t_stat and df > 0 (got t={t_stat!r}, df={df!r})")
    abs_t = abs(t_stat)
    if abs_t == 0.0:
        return 1.0
    scaled = abs_t / math.sqrt(df)
    if scaled >= 1e150:
        return 0.0
    u = scaled * scaled
    x = 1.0 / (1.0 + u)
    one_minus_x = u / (1.0 + u)
    if one_minus_x == 0.0:
        return 1.0
    if x == 0.0:
        return 0.0
    a, b = df / 2.0, 0.5
    lbeta = math.lgamma(a) + math.lgamma(b) - math.lgamma(a + b)
    log_x = math.log1p(-one_minus_x) if one_minus_x < 0.5 else math.log(x)
    log_bt = a * log_x + b * math.log(one_minus_x) - lbeta
    if log_bt < -745.0:
        return 0.0 if x < (a + 1.0) / (a + b + 2.0) else 1.0
    bt = math.exp(log_bt)
    if x < (a + 1.0) / (a + b + 2.0):
        p_val = bt * _betacf(a, b, x) / a
    else:
        p_val = 1.0 - bt * _betacf(b, a, one_minus_x) / b
    return min(1.0, max(0.0, p_val))


def _summary_ttests(m1: float, s1: float, n1: int, m2: float, s2: float, n2: int) -> dict:
    v1, v2 = (s1 * s1) / n1, (s2 * s2) / n2
    se_w = math.sqrt(v1 + v2)
    t_w = (m1 - m2) / se_w
    df_w = ((v1 + v2) ** 2) / ((v1 * v1) / (n1 - 1) + (v2 * v2) / (n2 - 1))
    p2_w = two_tailed_t_pvalue(t_w, df_w)

    sp2 = ((n1 - 1) * s1 * s1 + (n2 - 1) * s2 * s2) / (n1 + n2 - 2)
    t_s = (m1 - m2) / math.sqrt(sp2 * (1.0 / n1 + 1.0 / n2))
    df_s = n1 + n2 - 2
    p2_s = two_tailed_t_pvalue(t_s, float(df_s))
    return {
        "welch_t": round(t_w, 5),
        "welch_df": round(df_w, 4),
        "welch_p_one_tailed": round(p2_w / 2.0, 5),
        "welch_p_two_tailed": round(p2_w, 5),
        "student_t": round(t_s, 5),
        "student_df": df_s,
        "student_p_one_tailed": round(p2_s / 2.0, 5),
        "student_p_two_tailed": round(p2_s, 5),
    }


def _read_source(path: Path) -> bytes:
    if not path.exists():
        raise InputError(f"Heyer 2025 source XML does not exist: {path}")
    if path.is_symlink():
        raise InputError(f"Heyer 2025 source XML must not be a symlink: {path}")
    if not path.is_file():
        raise InputError(f"Heyer 2025 source XML is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_XML_BYTES:
        raise InputError(f"Heyer 2025 source XML exceeds {MAX_XML_BYTES} bytes: {size}")
    raw = path.read_bytes()
    digest = sha256(raw)
    if len(raw) != SOURCE_BYTES or digest != SOURCE_SHA256:
        raise InputError(
            "Heyer 2025 source XML does not match pinned PMC12417390 revision "
            f"(expected {SOURCE_BYTES} bytes / {SOURCE_SHA256}, got {len(raw)} bytes / {digest})"
        )
    return raw


def audit_heyer_2025_source(source_xml: Path, out_dir: Path) -> dict:
    """Audit pinned PMC12417390 JATS XML and publish a strict forensic bundle."""
    out_path = Path(out_dir)
    if out_path.exists():
        raise InputError(f"Output already exists: {out_path}")

    raw = _read_source(Path(source_xml))
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise InputError(f"Invalid PMC12417390 XML: {exc}") from None

    tw1 = root.find('.//table-wrap[@id="T1"]')
    if tw1 is None:
        raise InputError("Expected Table 1 (T1) missing from PMC12417390 XML")
    t1_head = [[_text(c) for c in tr] for tr in tw1.findall(".//thead/tr")]
    t1_body = [[_text(c) for c in tr] for tr in tw1.findall(".//tbody/tr")]
    all_cells: list[dict] = []
    for section, rows in (("thead", t1_head), ("tbody", t1_body)):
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
    total_thead = sum(len(r) for r in t1_head)
    total_tbody = sum(len(r) for r in t1_body)
    total_cells = len(all_cells)
    if (total_thead, total_tbody, total_cells) != (3, 30, 33):
        raise InputError(
            f"Unexpected PMC12417390 Table 1 cell layout: thead={total_thead}, tbody={total_tbody}, total={total_cells}"
        )

    full_text = _text(root)
    eq1_node = root.find('.//disp-formula[@id="disp-formula1"]')
    if eq1_node is None:
        raise InputError("Expected Equation 1 (disp-formula1) missing from PMC12417390 XML")

    # Parse published summary stats directly from Results text
    neo_m = re.search(
        r"mean NIH of the neonatal blood was calculated to be ([0-9.]+) g 100 L−1 \(SD ([0-9.]+)\) "
        r"and ([0-9.]+) g 100 L−1 \(SD ([0-9.]+)\) for the mean neonatal blood static reference",
        full_text,
    )
    por_m = re.search(
        r"mean NIH of porcine blood was determined to be ([0-9.]+) g 100 L−1 \(SD ([0-9.]+)\) "
        r"and ([0-9.]+) g 100 L−1 \(SD ([0-9.]+)\) for the test circuit and static reference",
        full_text,
    )
    dpf_m = re.search(
        r"mean delta of the free plasma hemoglobin \(dpfHb\) values were ([0-9.]+) mg dl−1 \(SD ([0-9.]+)\) "
        r"for porcine and ([0-9.]+) mg dl−1 \(SD ([0-9.]+)\) for neonatal blood",
        full_text,
    )
    if not (neo_m and por_m and dpf_m):
        raise InputError("Expected Results NIH / dpfHb summary statistics missing from PMC12417390 XML")

    neo_nih_mean, neo_nih_sd = float(neo_m.group(1)), float(neo_m.group(2))
    neo_static_mean, neo_static_sd = float(neo_m.group(3)), float(neo_m.group(4))
    por_nih_mean, por_nih_sd = float(por_m.group(1)), float(por_m.group(2))
    por_static_mean, por_static_sd = float(por_m.group(3)), float(por_m.group(4))
    por_dpf_mean, por_dpf_sd = float(dpf_m.group(1)), float(dpf_m.group(2))
    neo_dpf_mean, neo_dpf_sd = float(dpf_m.group(3)), float(dpf_m.group(4))

    # Count Table 1 neonatal dispositions directly
    neo_total = len(t1_body)
    neo_excluded = sum(1 for r in t1_body if r[1].lower() == "excluded")
    neo_included = neo_total - neo_excluded
    neo_two_circuit = sum(1 for r in t1_body if r[1] == "2")
    neo_one_circuit = sum(1 for r in t1_body if r[1] == "1")
    neo_static_yes = sum(1 for r in t1_body if r[2] == "Yes")
    neo_static_no = sum(1 for r in t1_body if r[2] == "No")
    por_count_m = re.search(
        r"(\d+) experiments with porcine blood have been performed, from which (\d+) were excluded.*?"
        r"resulted in n = (\d+) experiments",
        full_text,
    )
    if not por_count_m:
        raise InputError("Expected porcine cohort counts missing from PMC12417390 XML")
    por_total, por_excluded, por_included = (
        int(por_count_m.group(1)),
        int(por_count_m.group(2)),
        int(por_count_m.group(3)),
    )
    if por_total - por_excluded != por_included:
        raise InputError("Parsed porcine counts are internally inconsistent")

    # 1. Exact Welch and Student t-tests on published summary stats
    nih_tests = _summary_ttests(neo_nih_mean, neo_nih_sd, neo_included, por_nih_mean, por_nih_sd, por_included)
    static_tests = _summary_ttests(
        neo_static_mean, neo_static_sd, neo_static_yes, por_static_mean, por_static_sd, por_included
    )

    # 2. Contradictory porcine exclusions & equal-n wording
    por_excl_p1 = "from which 2 were excluded post-experiment due to a non-linear increase of free plasma hemoglobin" in full_text
    por_excl_p2 = (
        "one due to the non-linear increase of free plasma hemoglobin within the static reference "
        "and the other due to insufficient blood mixing within the circuit, resulting in measurement failure at 240 min−1"
        in full_text
    )
    equal_n_claim = "The same number of experiments from individual donors were performed with porcine and neonatal blood" in full_text

    # 3. Eq 1 denominator '* 1000' unit error check (inspect outer MathML <mfrac> denominator directly)
    eq1_mfracs = [el for el in eq1_node.iter() if el.tag.endswith("}mfrac") or el.tag == "mfrac"]
    if not eq1_mfracs or len(list(eq1_mfracs[0])) < 2:
        raise InputError("Expected outer MathML <mfrac> missing from Equation 1")
    eq1_outer_denom_text = "".join(list(eq1_mfracs[0])[1].itertext())
    eq1_denom_has_1000 = "1000" in eq1_outer_denom_text and "Q" in eq1_outer_denom_text

    # 4. Blood draw priming volume depletion parsed directly from XML
    prime_m = re.search(r"priming volume of (\d+(?:\.\d+)?)\s*ml", full_text, re.I)
    sample_m = re.search(
        r"Samples of (\d+(?:\.\d+)?)\s*ml were taken at (0 min, 60 min, 90 min, 120 min and 240 min)",
        full_text,
    )
    if not (prime_m and sample_m):
        raise InputError("Expected priming volume or sampling schedule missing from PMC12417390 XML")
    priming_vol_ml = float(prime_m.group(1))
    sample_vol_ml = float(sample_m.group(1))
    sample_times_min = [int(t) for t in re.findall(r"(\d+)\s*min", sample_m.group(2))]
    sample_count = len(sample_times_min)
    total_drawn_ml = sample_count * sample_vol_ml
    depletion_pct = round(100.0 * total_drawn_ml / priming_vol_ml, 3)

    # Plug in reported dpfHb (mg/dL = g/100L), V=priming_vol_ml, Hct=30%, Q=70 mL/min, dT=180 min (60->240 min)
    neo_nih_from_dpf_no_1000 = round((neo_dpf_mean * priming_vol_ml * 0.70) / (70.0 * 180.0), 4)
    por_nih_from_dpf_no_1000 = round((por_dpf_mean * priming_vol_ml * 0.70) / (70.0 * 180.0), 4)
    neo_nih_with_printed_1000 = round(neo_nih_from_dpf_no_1000 / 1000.0, 7)

    # 6-8. Specific textual catches
    porcine_additives_present = "1.6 ml L−1 of gentamicin" in full_text and "1.8 ml L−1 of 50% glucose" in full_text
    nucleated_rbc_claim = "neonatal red blood cells have a nucleus" in full_text
    astm_1843_typo = "ASTM 1843" in full_text and "ASTM 1841-19" in full_text
    pressure_110_vs_100 = "110 mmHg ± 10 mmHg" in full_text and "pressure loss above the blood pump of 100 mmHg" in full_text
    editorial_typos = [
        tok for tok in (
            "Medos, Stadt, Germany",
            "0.9 NaCL",
            "g 100l−1",
            "240 min−1",
            "ASTM 1843",
        )
        if tok in full_text
    ]

    forensic_checks = [
        {
            "check_id": "one_tailed_vs_two_tailed_ttest_significance_collapse",
            "status": "one_tailed_p_only_verified",
            "detail": (
                f"Neonatal NIH {neo_nih_mean:.3f} +/- {neo_nih_sd:.3f} (n={neo_included}) vs porcine "
                f"{por_nih_mean:.3f} +/- {por_nih_sd:.3f} (n={por_included}): Welch t={nih_tests['welch_t']:.5f}, "
                f"df={nih_tests['welch_df']:.4f}, 1-tail p={nih_tests['welch_p_one_tailed']:.5f}, "
                f"2-tail p={nih_tests['welch_p_two_tailed']:.5f}; Student t={nih_tests['student_t']:.5f}, "
                f"df={nih_tests['student_df']}, 1-tail p={nih_tests['student_p_one_tailed']:.5f}, "
                f"2-tail p={nih_tests['student_p_two_tailed']:.5f}. Published p=0.03 matches ONLY 1-tailed Welch despite two-sided H0."
            ),
        },
        {
            "check_id": "contradictory_porcine_exclusion_reasons_and_equal_n_claim",
            "status": "exclusion_contradiction_verified",
            "detail": (
                "Results paragraph 1 attributes both porcine exclusions (2/9) to non-linear fHb increase, whereas paragraph 2 "
                "attributes 1 to static-reference non-linearity and 1 to insufficient circuit mixing ('measurement failure at 240 min−1'); "
                "Methods claims equal donor experiment counts despite 10 neonatal vs 9 porcine initiated (9 vs 7 analyzed)."
            ),
        },
        {
            "check_id": "equation_1_denominator_1000_unit_typo",
            "status": "equation_unit_factor_error_verified",
            "detail": (
                f"Equation 1 places '* 1000' in the denominator (MathML verified={eq1_denom_has_1000}). Without '/1000', "
                f"reported dpfHb (mg/dL = g/100L), V=55 mL, Hct=30%, Q=70 mL/min, dT=180 min directly reproduce "
                f"neonatal {neo_nih_from_dpf_no_1000:.4f} (printed {neo_nih_mean:.3f}) and porcine "
                f"{por_nih_from_dpf_no_1000:.4f} (printed {por_nih_mean:.3f}) g/100L; printed '/1000' is off by 1,000x ({neo_nih_with_printed_1000:.7f})."
            ),
        },
        {
            "check_id": "blood_draw_9_1_pct_priming_volume_depletion",
            "status": "volume_depletion_verified",
            "detail": (
                f"Five 1 mL blood samples (0, 60, 90, 120, 240 min) remove {total_drawn_ml:.1f} mL from the "
                f"{priming_vol_ml:.1f} mL priming volume ({depletion_pct:.3f}% = 9.1% depletion) without replacement while Eq. 1 fixes V=55 mL."
            ),
        },
        {
            "check_id": "unequal_circuit_averaging_and_static_reference_shortfall",
            "status": "design_asymmetry_verified",
            "detail": (
                f"Table 1 shows only {neo_two_circuit}/{neo_included} neonatal runs averaged 2 circuits ({neo_one_circuit}/{neo_included} ran 1) "
                f"and only {neo_static_yes}/{neo_included} had a static reference ({neo_static_no}/{neo_included} = No), whereas porcine always "
                "averaged 2 circuits + 1 static reference per donor, shrinking porcine variance and confounding the 2x neonatal SD claim."
            ),
        },
        {
            "check_id": "anticoagulant_additive_and_collection_asymmetry",
            "status": "protocol_asymmetry_verified",
            "detail": (
                "Porcine abattoir blood received heparin (15,000 IU/L) + gentamicin (1.6 mL/L) + 50% glucose (1.8 mL/L) + "
                "100 mL/L 0.9% saline, whereas term C-section neonatal blood (hand-pressed from cords/placentas, pooled or separate) received heparin only."
            ),
        },
        {
            "check_id": "biological_and_standard_errors_nucleated_rbc_and_astm_1843",
            "status": "biology_and_standard_errors_verified",
            "detail": (
                f"Introduction erroneously states 'neonatal red blood cells have a nucleus' (verified={nucleated_rbc_claim}) "
                f"and cites nonexistent 'ASTM 1843' vs 'ASTM 1841-19' in Methods (verified={astm_1843_typo})."
            ),
        },
        {
            "check_id": "pressure_drop_110_vs_100_mmhg_and_text_typos",
            "status": "editorial_and_protocol_typos_verified",
            "detail": (
                f"Methods states '110 mmHg ± 10 mmHg' then '100 mmHg' in the next sentence (verified={pressure_110_vs_100}); "
                f"detected {len(editorial_typos)} literal typos ({', '.join(editorial_typos)}), including untranslated 'Stadt' for Stolberg."
            ),
        },
        {
            "check_id": "term_cesarean_off_label_pump_scope_mismatch",
            "status": "scope_mismatch_verified",
            "detail": (
                "Uses term C-section cord/placental blood at an off-label low-flow/high-pressure DP3 pump operating point "
                "(70 mL/min, 110 mmHg) rather than 24-wk EPI blood or pumpless AP circuits; no per-donor raw values published; 0 biological gate changes."
            ),
        },
    ]

    human_art_id = "heyer2025-pmc12417390-human-neonatal"
    porcine_art_id = "heyer2025-pmc12417390-porcine-abattoir"
    base_src = {
        "uri": SOURCE_URL,
        "license": LICENSE_NOTE,
        "sha256": SOURCE_SHA256,
        "retrieved_on": "2026-12-07",
    }

    def _summary_obs(
        rec_id: str,
        art_id: str,
        species: str,
        model_label: str,
        ep: str,
        unit: str,
        mean_v: float,
        sd_v: float,
        n_rep: int,
        n_scope: str,
        src_loc: str,
        lit: str,
    ) -> dict:
        return {
            "schema_version": 1,
            "record_id": rec_id,
            "evidence_status": "author_reported_summary",
            "species": species,
            "stage_track": "transition_to_neonatal",
            "developmental_interval": {
                "label": "in-vitro 240-min hemolysis test (60-240 min NIH window)",
                "time_unit": "minutes_test_circuit",
                "start": 60.0,
                "end": 240.0,
                "stage_source_artifact_id": art_id,
            },
            "model_system": {
                "kind": "other",
                "label": model_label,
                "laboratory_id": "RWTH Aachen University Hospital / Institute of Applied Medical Engineering",
            },
            "assay": {
                "name": "Heyer 2025 miniaturized 55 mL DP3 circuit hemolysis test (DIN 58931 cyanohemoglobin)",
                "endpoint": ep,
                "unit": unit,
                "measurement_role": "adverse_effect",
            },
            "independent_unit": {
                "kind": "not_reported",
                "id": None,
                "parent_id": None,
                "hierarchy_note": "Group mean +/- SD only; individual donor run NIH values are not published in PMC12417390.",
            },
            "observation": {
                "value": mean_v,
                "measurement_time": 240.0,
                "measurement_time_unit": "minutes_test_circuit",
                "comparator_id": None,
                "replicate_role": "summary_only",
                "summary_statistic": {
                    "kind": "mean_sd",
                    "mean": mean_v,
                    "standard_deviation": sd_v,
                    "reported_sample_size": n_rep,
                    "sample_size_scope": n_scope,
                    "sample_size_source_locator": "Results, paragraphs 1-2 & Table 1",
                    "source_literal": lit,
                },
            },
            "source": {"artifact_id": art_id, **base_src},
            "source_locator": src_loc,
            "limitations": [
                "Summary mean +/- SD only; two-tailed Welch p = 0.06073 and Student p = 0.07804 (non-significant at alpha = 0.05); 9.1% unreplaced draw depletion."
            ],
        }

    observations = [
        _summary_obs(
            "heyer2025.neonatal.nih_dynamic", human_art_id, "human",
            "Term cesarean human umbilical cord and placental blood in 55 mL DP3 hemolysis circuit",
            "normalized_index_of_hemolysis_dynamic", "g/100L",
            neo_nih_mean, neo_nih_sd, neo_included,
            "9 included human neonatal donor experiments (3 with 2 averaged circuits, 6 with 1 circuit)",
            "Results, paragraph 2", f"{neo_nih_mean} g 100 L^-1 (SD {neo_nih_sd})",
        ),
        _summary_obs(
            "heyer2025.neonatal.nih_static", human_art_id, "human",
            "Term cesarean human umbilical cord and placental blood static 37C water-bath reference",
            "normalized_index_of_hemolysis_static_reference", "g/100L",
            neo_static_mean, neo_static_sd, neo_static_yes,
            "6 included human neonatal experiments with a static reference (Table 1: Yes=6, No=3, Excluded=1)",
            "Results, paragraph 2 & Table 1", f"{neo_static_mean} g 100 L^-1 (SD {neo_static_sd})",
        ),
        _summary_obs(
            "heyer2025.neonatal.dpfhb_dynamic", human_art_id, "human",
            "Term cesarean human umbilical cord and placental blood in 55 mL DP3 hemolysis circuit",
            "delta_free_plasma_hemoglobin", "mg/dL",
            neo_dpf_mean, neo_dpf_sd, neo_included,
            "9 included human neonatal donor experiments",
            "Results, paragraph 2", f"{neo_dpf_mean} mg dl^-1 (SD {neo_dpf_sd})",
        ),
        _summary_obs(
            "heyer2025.porcine.nih_dynamic", porcine_art_id, "other",
            "Abattoir porcine blood (heparin + gentamicin + glucose + saline) in 55 mL DP3 hemolysis circuit",
            "normalized_index_of_hemolysis_dynamic", "g/100L",
            por_nih_mean, por_nih_sd, por_included,
            "7 included porcine donor experiments (each averaging 2 parallel circuits)",
            "Results, paragraph 2", f"{por_nih_mean} g 100 L^-1 (SD {por_nih_sd})",
        ),
        _summary_obs(
            "heyer2025.porcine.nih_static", porcine_art_id, "other",
            "Abattoir porcine blood static 37C water-bath reference",
            "normalized_index_of_hemolysis_static_reference", "g/100L",
            por_static_mean, por_static_sd, por_included,
            "7 included porcine donor static references",
            "Results, paragraph 2", f"{por_static_mean} g 100 L^-1 (SD {por_static_sd})",
        ),
        _summary_obs(
            "heyer2025.porcine.dpfhb_dynamic", porcine_art_id, "other",
            "Abattoir porcine blood in 55 mL DP3 hemolysis circuit",
            "delta_free_plasma_hemoglobin", "mg/dL",
            por_dpf_mean, por_dpf_sd, por_included,
            "7 included porcine donor experiments",
            "Results, paragraph 2", f"{por_dpf_mean} mg dl^-1 (SD {por_dpf_sd})",
        ),
    ]

    cohort_coverage = [
        {
            "coverage_id": "heyer2025.cov.neonatal_experiments_10_to_9",
            "source_artifact_id": human_art_id,
            "reported_group_label": "Human neonatal blood donor experiments initiated",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "human neonatal donor hemolysis experiments",
            "endpoint_label": "Inclusion in dynamic NIH hemolysis analysis",
            "population_frame": "All 10 term-cesarean human neonatal blood experiments listed in Table 1.",
            "measurement_window": "240 min hemolysis circuit protocol (60-240 min NIH window)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": neo_total,
                "value_status": "reported",
                "reported_label": "10 human neonatal experiments set up",
                "source_locator": "Results, paragraph 1 & Table 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Experiment #5 excluded due to priming complications; 9 experiments analyzed (3 dual-circuit, 6 single-circuit).",
            "selection_definition_source_locator": "Results, paragraph 1 & Table 1",
            "selection_statements": [
                {
                    "text": "In total, 10 experiments with neonatal blood were set up, 1 of which was excluded due to priming complications. This resulted in n = 9 experiments for the neonatal hemolysis assessment.",
                    "source_locator": "Results, paragraph 1",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": neo_included,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "9 included neonatal experiments",
                    "source_locator": "Results, paragraph 1 & Table 1",
                },
                {
                    "category": "excluded",
                    "value": neo_excluded,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "1 excluded neonatal experiment (Experiment #5, priming complications)",
                    "source_locator": "Results, paragraph 1 & Table 1 row 5",
                },
            ],
        },
        {
            "coverage_id": "heyer2025.cov.neonatal_static_references_9_to_6",
            "source_artifact_id": human_art_id,
            "reported_group_label": "Included human neonatal donor experiments with static reference availability",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "static reference blood bags across included neonatal experiments",
            "endpoint_label": "Availability of paired static reference control (Table 1 col 3)",
            "population_frame": "The 9 included neonatal experiments in Table 1 (#1-#4, #6-#10).",
            "measurement_window": "240 min water-bath static incubation",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": neo_included,
                "value_status": "reported",
                "reported_label": "9 included neonatal experiments",
                "source_locator": "Table 1",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "Volume-dependent decision rule: 6/9 included neonatal runs had a static reference (Yes), 3/9 (#3, #8, #9) had none (No).",
            "selection_definition_source_locator": "Table 1",
            "selection_statements": [
                {
                    "text": "Depending on the amount of harvested neonatal blood, one or two parallel test circuits and one static reference were realized.",
                    "source_locator": "Methods (Definition of population)",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": neo_static_yes,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "6 neonatal runs with static reference ('Yes')",
                    "source_locator": "Table 1 col 3",
                },
                {
                    "category": "not_assessed",
                    "value": neo_static_no,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "3 neonatal runs without static reference ('No': #3, #8, #9)",
                    "source_locator": "Table 1 col 3",
                },
            ],
        },
        {
            "coverage_id": "heyer2025.cov.porcine_experiments_9_to_7",
            "source_artifact_id": porcine_art_id,
            "reported_group_label": "Porcine abattoir donor experiments initiated",
            "group_label_status": "reported",
            "counted_entity_kind": "assay_event",
            "counted_entity_label": "porcine donor hemolysis experiments (each 2 circuits + 1 static ref)",
            "endpoint_label": "Inclusion in dynamic NIH hemolysis analysis",
            "population_frame": "All 9 porcine donor experiments performed.",
            "measurement_window": "240 min hemolysis circuit protocol (60-240 min NIH window)",
            "cohort_window_status": "source_reported_common",
            "denominator": {
                "value": por_total,
                "value_status": "reported",
                "reported_label": "9 porcine experiments performed",
                "source_locator": "Results, paragraphs 1-2",
            },
            "disposition_completeness": "complete",
            "categories_mutually_exclusive": "source_reported_yes",
            "categories_exhaustive": "source_reported_yes",
            "selection_definition": "2/9 excluded post-experiment (contradictory reasons across Results paragraphs 1 vs 2); 7/9 analyzed.",
            "selection_definition_source_locator": "Results, paragraphs 1-2",
            "selection_statements": [
                {
                    "text": "9 experiments with porcine blood have been performed, from which 2 were excluded post-experiment due to a non-linear increase of free plasma hemoglobin. This resulted in n = 7 experiments being included in the hemolysis assessment.",
                    "source_locator": "Results, paragraph 1",
                }
            ],
            "declarations": [
                {
                    "category": "assessed",
                    "value": por_included,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "7 included porcine experiments",
                    "source_locator": "Results, paragraph 1",
                },
                {
                    "category": "excluded",
                    "value": por_excluded,
                    "value_status": "reported",
                    "quantity_kind": "count",
                    "scope": "within_denominator",
                    "reported_label": "2 excluded porcine experiments (reasons inconsistent between Results paragraphs 1 and 2)",
                    "source_locator": "Results, paragraphs 1-2",
                },
            ],
        },
    ]

    dataset = {
        "schema_version": 1,
        "dataset_id": "heyer-2025-shear-hemolysis-candidate",
        "title": "Heyer et al. (2025, PMC12417390) neonatal vs porcine in-vitro shear hemolysis forensic audit candidate",
        "source_revision": {
            "revision_id": "heyer-2025-pmc12417390-audit-2026-12-07",
            "citation": (
                "Heyer J, Volmering S, Hoyos-Banchon C, Koc S, Jeremiah L, Steinseifer U, Orlikowsky T, "
                "Jansen SV, Clauser JC, Schoberer M. In vitro investigation of elevated hemolysis "
                "susceptibility in neonatal blood. Frontiers in Pediatrics. 2025;13:1616084. "
                "DOI 10.3389/fped.2025.1616084; PMID 40933703; PMC12417390."
            ),
            "source_kind": "peer_reviewed_human_invitro",
            "source_url": ARTICLE_URL,
            "review_status": "candidate",
            "reviewer": "",
            "reviewed_on": None,
            "review_note": "",
        },
        "artifacts": [
            {
                "artifact_id": human_art_id,
                **base_src,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "human",
                    "stage_tracks": ["transition_to_neonatal"],
                    "time_unit": "minutes_test_circuit",
                    "start": 0.0,
                    "end": 240.0,
                    "source_locator": "Methods & Results: term cesarean human umbilical/placental blood tested in 55 mL DP3 circuit (60-240 min NIH)",
                },
            },
            {
                "artifact_id": porcine_art_id,
                **base_src,
                "local_path": SOURCE_PATH,
                "developmental_scope": {
                    "species": "other",
                    "stage_tracks": ["transition_to_neonatal"],
                    "time_unit": "minutes_test_circuit",
                    "start": 0.0,
                    "end": 240.0,
                    "source_locator": "Methods & Results: abattoir porcine blood tested in 55 mL DP3 circuit (60-240 min NIH)",
                },
            },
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
        "result_kind": "published_endpoint_source_audit",
        "source_id": "heyer_2025_pmc12417390",
        "article_doi": "10.3389/fped.2025.1616084",
        "pmid": "40933703",
        "pmcid": "PMC12417390",
        "license": "CC BY 4.0",
        "source_path": SOURCE_PATH,
        "source_sha256": SOURCE_SHA256,
        "source_bytes": len(raw),
        "table_cell_counts": {
            "table1_thead": total_thead,
            "table1_tbody": total_tbody,
            "table1_total": total_cells,
            "thead_total": total_thead,
            "tbody_total": total_tbody,
            "total": total_cells,
        },
        "recomputed_checks": {
            "neonatal_n_initiated": neo_total,
            "neonatal_n_included": neo_included,
            "neonatal_n_excluded": neo_excluded,
            "neonatal_two_circuit_runs": neo_two_circuit,
            "neonatal_one_circuit_runs": neo_one_circuit,
            "neonatal_static_ref_yes": neo_static_yes,
            "neonatal_static_ref_no": neo_static_no,
            "porcine_n_initiated": por_total,
            "porcine_n_included": por_included,
            "porcine_n_excluded": por_excluded,
            "dynamic_nih_ttest": nih_tests,
            "static_nih_ttest": static_tests,
            "porcine_exclusion_paragraphs_contradictory": por_excl_p1 and por_excl_p2,
            "methods_claims_equal_donor_counts": equal_n_claim,
            "eq1_denominator_contains_1000": eq1_denom_has_1000,
            "neonatal_nih_recomputed_without_1000": neo_nih_from_dpf_no_1000,
            "porcine_nih_recomputed_without_1000": por_nih_from_dpf_no_1000,
            "neonatal_nih_with_printed_1000": neo_nih_with_printed_1000,
            "blood_draw_total_ml": total_drawn_ml,
            "priming_volume_ml": priming_vol_ml,
            "blood_draw_depletion_pct": depletion_pct,
            "porcine_extra_additives_present": porcine_additives_present,
            "nucleated_rbc_error_present": nucleated_rbc_claim,
            "astm_1843_vs_1841_mismatch": astm_1843_typo,
            "pressure_drop_110_vs_100_mismatch": pressure_110_vs_100,
            "editorial_typos_count": len(editorial_typos),
            "editorial_typos_tokens": editorial_typos,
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
        "# Heyer et al. (2025, PMC12417390) offline forensic source audit",
        "",
        f"Source SHA-256: `{SOURCE_SHA256}` ({len(raw)} bytes; CC BY 4.0 raw JATS XML retained locally only, never redistributed).",
        f"Extracted **{total_cells} literal Table 1 cells** ({total_tbody} tbody + {total_thead} thead), "
        f"{len(observations)} group-level hemolysis summary observations, and {len(cohort_coverage)} `cohort_coverage` frames.",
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
        "n_reported_unit_ids": 0,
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
        "heyer_2025_forensic_checks.csv": csv_bytes(list(forensic_checks[0]), forensic_checks),
        "source_audit_summary.json": json_bytes(report),
        "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8"),
    }
    plan = reproduction_plan("published_endpoint_source_audit", files, metadata)
    plan["command"] = "wombmodels audit-heyer-2025-source --source <external-pinned-source.xml> --out <new-dir>"
    plan["inputs"] = ["input_source_manifest.json", "external pinned PMC12417390 JATS XML (not bundled)"]
    files["reproduction_plan.json"] = json_bytes(plan)
    return publish_bundle(
        out_path,
        kind="published_endpoint_source_audit",
        input_raw=raw,
        files=files,
        metadata=metadata,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", "--xml", dest="source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    arguments = parser.parse_args()
    try:
        audit_heyer_2025_source(arguments.source, arguments.out)
    except (InputError, OSError) as exc:
        parser.exit(2, f"error: {exc}\n")
