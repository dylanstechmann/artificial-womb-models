"""Validate evidence without pooling species, stages, or source classes."""
from __future__ import annotations

import json
import math
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from xml.sax.saxutils import escape

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json

CLAIM_STATUSES = {
    "source_reported",
    "discussion_scope",
    "announced",
    "unassessed",
    "undemonstrated",
}
REVIEW_TIERS = {
    "owner_reviewed_external_pending",
    "external_peer_reviewed",
}
SOURCE_KIND_EXPECTED_STATUS = {
    # Peer-reviewed measured empirical / experimental / observational classes:
    "peer_reviewed_animal": "source_reported",
    "peer_reviewed_human_invitro": "source_reported",
    "peer_reviewed_human_exvivo": "source_reported",
    "peer_reviewed_human_invivo_observational": "source_reported",
    "peer_reviewed_human_clinical_cohort": "source_reported",
    # Non-measured / preliminary / announcement / press / governance / repository classes:
    # Cannot satisfy source_reported measured-outcome claims or establish transition continuity.
    "conference_abstract_or_poster": "announced",
    "unreviewed_preprint": "announced",
    "institution_announcement": "announced",
    "institutional_annual_report": "announced",
    "business_press": "announced",
    "regulator_discussion": "discussion_scope",
    "qualitative_trial_governance": "discussion_scope",
    "public_repository_candidate": "discussion_scope",
}
SOURCE_KINDS = set(SOURCE_KIND_EXPECTED_STATUS)
MEASURED_SOURCE_KINDS = {
    kind for kind, expected_status in SOURCE_KIND_EXPECTED_STATUS.items()
    if expected_status == "source_reported"
}
PROTECTED_CLAIMS = {"complete-human-gestation", "surrogacy-replacement", "fewer-congenital-defects"}

SPECIES_GROUP_ORDER = (
    "Human (Homo sapiens)",
    "Cynomolgus monkey (Macaca fascicularis)",
    "Mouse (Mus musculus)",
    "Sheep (Ovis aries)",
    "Pig (Sus scrofa)",
)

_SOURCE_KIND_STYLE = {
    "peer_reviewed_animal": ("#e8f1fb", "#1f5fa8", "none", "Peer-reviewed animal"),
    "peer_reviewed_human_invitro": ("#e6f5f1", "#0f7b6c", "none", "Peer-reviewed human in-vitro"),
    "peer_reviewed_human_exvivo": ("#edf7eb", "#2e6b2e", "none", "Peer-reviewed human ex-vivo"),
    "peer_reviewed_human_invivo_observational": ("#f2eefb", "#5c3d99", "none", "Peer-reviewed human in-vivo obs."),
    "peer_reviewed_human_clinical_cohort": ("#e9f4f9", "#1d657d", "none", "Peer-reviewed human NICU cohort"),
    "conference_abstract_or_poster": ("#fff6e5", "#9a6700", "5 3", "Conference abstract / poster"),
    "unreviewed_preprint": ("#fff1e6", "#b3541e", "5 3", "Unreviewed preprint"),
    "institution_announcement": ("#fdeef2", "#a1355c", "5 3", "Institutional announcement"),
    "institutional_annual_report": ("#f9eef7", "#7d3571", "5 3", "Institutional annual report"),
    "business_press": ("#fceaea", "#8f2424", "3 3", "Business press"),
    "regulator_discussion": ("#f2f3f5", "#4a5568", "4 3", "Regulator discussion"),
    "qualitative_trial_governance": ("#eef0f6", "#434f7a", "4 3", "Qualitative trial governance"),
    "public_repository_candidate": ("#f3f1ea", "#6b5b2a", "2 3", "Public repository candidate"),
}

_SPECIES_FAILURE_WALL_DEFAULTS = {
    "Human (Homo sapiens)": (
        "Day-14 in-vitro wall (no vascularized exchange); "
        "Week 3 -> Week 22 chasm (0 living ex-utero support); "
        "90% 22-23 wk UVC malposition; 67->15->5 term cord cannulation attrition; "
        "0/5 transitions reported."
    ),
    "Cynomolgus monkey (Macaca fascicularis)": (
        "Largest drop d.p.f. 9-13; Day-25 structural collapse after 1-2 d; "
        "no fetal handoff, birth, or postnatal outcome."
    ),
    "Mouse (Mus musculus)": (
        "E11 yolk-sac circulation failure & pericardial effusion; "
        "E12.5 preprint 10-20% morphology + yolk-sac opening; no birth."
    ),
    "Sheep (Ovis aries)": (
        "90-125 dGA late start only; 15/27 (55.6%) pre-Day-14 loss (Kosaka); "
        "reduced organ growth (Usuda); bulk-channel confounding."
    ),
    "Pig (Sus scrofa)": (
        "0/13 planned survival, 100% hydrops by 46.4 h mean (Charest-Pekeski/Kühle); "
        "7 h max (Abrao Trad); heart failure within days."
    ),
}


def classify_species_group(species: str) -> str:
    """Group free-text species/model descriptors into canonical atlas bands."""
    lower = species.lower()
    if any(token in lower for token in ("ovine", "sheep", "lamb", "ovis")):
        return "Sheep (Ovis aries)"
    if any(token in lower for token in ("pig", "porcine", "piglet", "sus scrofa")):
        return "Pig (Sus scrofa)"
    if any(token in lower for token in ("cynomolgus", "macaca", "monkey")):
        return "Cynomolgus monkey (Macaca fascicularis)"
    if any(token in lower for token in ("mouse", "murine", "mus musculus")):
        return "Mouse (Mus musculus)"
    if "human" in lower or "homo sapiens" in lower:
        return "Human (Homo sapiens)"
    return species


def _display_url_without_scheme(url: str) -> str:
    """Strip scheme prefix for offline HTML text display (zero http/https fetch surfaces)."""
    parsed = urlsplit(url)
    host = parsed.netloc
    path = parsed.path or ""
    query = f"?{parsed.query}" if parsed.query else ""
    fragment = f"#{parsed.fragment}" if parsed.fragment else ""
    return f"{host}{path}{query}{fragment}"


def _wrap_text(value: str, width: int, max_lines: int) -> list[str]:
    """Deterministic word-wrapper for SVG labels."""
    words = value.split()
    if not words:
        return [""]
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        if len(current) + 1 + len(word) <= width:
            current = f"{current} {word}"
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines - 1:
                break
    remaining_idx = sum(len(line.split()) for line in lines)
    tail_words = words[remaining_idx:]
    if tail_words:
        tail = " ".join(tail_words)
        if len(tail) > width:
            tail = tail[: max(1, width - 1)].rstrip() + "…"
        lines.append(tail)
    elif current and len(lines) < max_lines:
        lines.append(current[:width])
    return lines[:max_lines]


def _short_source_label(source: dict) -> str:
    """Compact deterministic label for one source pill inside an atlas cell."""
    title = source["title"]
    # Prefer Author (Year) style prefix when present, keeping pills concise and scannable.
    m = re.match(r"^([^,(]+?(?: et al\.)?)\s*\((\d{4}[^)]*)\)", title)
    if m:
        label = f"{m.group(1).strip()} ({m.group(2).strip()})"
    else:
        label = title.split(",")[0].strip()
    if len(label) > 26:
        label = label[:25].rstrip() + "…"
    return label


def text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 4000:
        raise InputError(f"{label} must be nonempty text of at most 4000 characters")
    return value


def indexed(items, label):
    if not isinstance(items, list) or not 1 <= len(items) <= 500:
        raise InputError(f"{label} must contain 1–500 objects")
    result = {}
    for item in items:
        if not isinstance(item, dict):
            raise InputError(f"{label} entries must be objects")
        identifier = text(item.get("id"), f"{label}.id")
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,95}", identifier) or identifier in result:
            raise InputError(f"Invalid or duplicate {label} ID: {identifier}")
        result[identifier] = item
    return result


def references(value, allowed, label, *, allow_empty=False):
    if (not isinstance(value, list) or (not value and not allow_empty)
            or not all(isinstance(item, str) for item in value)
            or len(set(value)) != len(value) or set(value) - set(allowed)):
        raise InputError(f"{label} must contain unique known IDs")
    return value


def unit_ids(value, label):
    """Validate bounded source unit identifiers without inventing missing IDs."""
    if (not isinstance(value, list) or len(value) > 1000
            or any(not isinstance(item, str)
                   or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}", item)
                   for item in value)
            or len(set(value)) != len(value)):
        raise InputError(f"{label} must contain at most 1000 unique stable unit IDs")
    return value


def interval_components(item, label):
    """Validate exact-axis numeric intervals without converting reported units."""
    components = item.get("interval_components", [])
    if not isinstance(components, list) or len(components) > 16:
        raise InputError(f"{label}.interval_components must contain at most 16 objects")
    result = {}
    expected_fields = {"axis", "unit", "minimum", "maximum"}
    for component in components:
        if not isinstance(component, dict) or set(component) != expected_fields:
            raise InputError(f"{label} interval components need axis, unit, minimum and maximum")
        axis, unit = component["axis"], component["unit"]
        if (not isinstance(axis, str) or not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", axis)
                or axis in result or not isinstance(unit, str)
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,63}", unit)):
            raise InputError(f"{label} interval axes and units must be unique stable identifiers")
        minimum, maximum = component["minimum"], component["maximum"]
        if (isinstance(minimum, bool) or not isinstance(minimum, (int, float))
                or isinstance(maximum, bool) or not isinstance(maximum, (int, float))):
            raise InputError(f"{label} interval bounds must be finite numbers with minimum <= maximum")
        try:
            finite_bounds = math.isfinite(float(minimum)) and math.isfinite(float(maximum))
        except OverflowError:
            finite_bounds = False
        if not finite_bounds or minimum > maximum:
            raise InputError(f"{label} interval bounds must be finite numbers with minimum <= maximum")
        result[axis] = {"axis": axis, "unit": unit, "minimum": minimum, "maximum": maximum}
    return result


def validate_review_tier(value, label: str) -> str:
    """Validate optional review_tier against explicit review-tier taxonomy."""
    if not isinstance(value, str) or value not in REVIEW_TIERS:
        raise InputError(f"{label} must be one of {sorted(REVIEW_TIERS)}")
    return value


def validate_ledger(ledger):
    if not isinstance(ledger, dict) or ledger.get("schema_version") != 1 or isinstance(ledger.get("schema_version"), bool):
        raise InputError("Evidence schema_version must be 1")
    try:
        reviewed_on = ledger.get("reviewed_on", "")
        if not isinstance(reviewed_on, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", reviewed_on):
            raise ValueError("Invalid calendar date representation")
        date.fromisoformat(reviewed_on)
    except (TypeError, ValueError) as exc:
        raise InputError("reviewed_on must be an ISO calendar date") from exc
    if "review_tier" in ledger:
        validate_review_tier(ledger["review_tier"], "ledger review_tier")
    text(ledger.get("scope"), "scope")
    stages = indexed(ledger.get("stages"), "stages")
    sources = indexed(ledger.get("sources"), "sources")
    claims = indexed(ledger.get("claims"), "claims")
    requirements = indexed(ledger.get("requirements"), "requirements")
    transitions = indexed(ledger.get("transitions"), "transitions")
    source_interval_scopes = {}
    for stage in stages.values():
        text(stage.get("label"), "stage label")
        text(stage.get("boundary"), "stage boundary")
    for source in sources.values():
        for field in ("title", "species", "interval", "boundary"):
            text(source.get(field), f"source {field}")
        if not isinstance(source.get("kind"), str) or source["kind"] not in SOURCE_KINDS:
            raise InputError("Unknown source kind")
        if "review_tier" in source:
            validate_review_tier(source["review_tier"], f"source {source['id']} review_tier")
        if "evidence_md_row" in source:
            row_num = source["evidence_md_row"]
            if type(row_num) is not int or not 1 <= row_num <= 500:
                raise InputError(f"Source {source['id']} evidence_md_row must be an integer in 1..500")
        if "failure_wall" in source:
            text(source["failure_wall"], f"source {source['id']} failure_wall")
        try:
            parsed = urlsplit(text(source.get("url"), "source url"))
        except ValueError as exc:
            raise InputError("Invalid source URL") from exc
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise InputError("Sources must use public HTTPS URLs")
        references(source.get("stage_ids"), stages, "source stages")
        source_interval_scopes[source["id"]] = interval_components(source, f"source {source['id']}")
    for claim in claims.values():
        for field in ("text", "species", "interval", "boundary"):
            text(claim.get(field), f"claim {field}")
        status = claim.get("status")
        if not isinstance(status, str) or status not in CLAIM_STATUSES:
            raise InputError("Unknown claim status")
        unit_ids(claim.get("unit_ids", []), f"claim {claim['id']} unit_ids")
        references(claim.get("stage_ids"), stages, "claim stages")
        references(claim.get("source_ids"), sources, "claim sources",
                   allow_empty=status in {"unassessed", "undemonstrated"})
        claim_intervals = interval_components(claim, f"claim {claim['id']}")
        if claim_intervals and not claim["source_ids"]:
            raise InputError(f"Claim {claim['id']} cannot assert structured intervals without a source")
        for source_id in claim["source_ids"]:
            source = sources[source_id]
            if claim["species"] != source["species"]:
                raise InputError(f"Claim {claim['id']} changes its source species/model")
            if set(claim["stage_ids"]) - set(source["stage_ids"]):
                raise InputError(f"Claim {claim['id']} extends its source stage coverage")
            source_intervals = source_interval_scopes[source_id]
            if source_intervals and not claim_intervals:
                raise InputError(f"Claim {claim['id']} omits structured intervals reported by source {source_id}")
            for axis, interval in claim_intervals.items():
                source_interval = source_intervals.get(axis)
                if (source_interval is None or interval["unit"] != source_interval["unit"]
                        or interval["minimum"] < source_interval["minimum"]
                        or interval["maximum"] > source_interval["maximum"]):
                    raise InputError(f"Claim {claim['id']} extends or changes source {source_id} interval {axis}")
            expected = SOURCE_KIND_EXPECTED_STATUS[source["kind"]]
            if status not in {expected, "unassessed", "undemonstrated"}:
                raise InputError(f"Claim {claim['id']} upgrades its source class")
        if claim["id"] in PROTECTED_CLAIMS and (status not in {"unassessed", "undemonstrated"}
                                                 or claim["species"] != "human"):
            raise InputError("Complete gestation and proposed human benefits remain unassessed/undemonstrated")
    if PROTECTED_CLAIMS - set(claims):
        raise InputError("Ledger must explicitly retain complete gestation and proposed benefit gaps")
    for requirement in requirements.values():
        text(requirement.get("text"), "requirement text")
        if not isinstance(requirement.get("status"), str) or requirement["status"] not in {"unassessed", "partially_documented"}:
            raise InputError("Requirement status must preserve incomplete evidence")
        references(requirement.get("stage_ids"), stages, "requirement stages")
        references(requirement.get("claim_ids"), claims, "requirement claims")
        if requirement["status"] == "partially_documented" and not any(
                claims[item]["status"] == "source_reported" for item in requirement["claim_ids"]):
            raise InputError("Partially documented requirements need a source-reported claim")
    for transition in transitions.values():
        from_stage = transition.get("from_stage_id")
        to_stage = transition.get("to_stage_id")
        if (not isinstance(from_stage, str) or from_stage not in stages
                or not isinstance(to_stage, str) or to_stage not in stages
                or from_stage == to_stage):
            raise InputError("Transitions need two distinct known stage IDs")
        for field in ("species", "required_observation", "boundary"):
            text(transition.get(field), f"transition {field}")
        continuity = transition.get("continuity_state")
        if not isinstance(continuity, str) or continuity not in {"demonstrated", "contradicted", "not_reported"}:
            raise InputError("Transition continuity_state must be demonstrated, contradicted or not_reported")
        transition_units = unit_ids(transition.get("unit_ids"), f"transition {transition['id']} unit_ids")
        if continuity == "not_reported" and transition_units:
            raise InputError("Unreported transition continuity cannot name unit IDs")
        if continuity != "not_reported" and not transition_units:
            raise InputError("Reported transition continuity needs source unit IDs")
        source_ids = references(transition.get("source_ids"), sources, "transition sources", allow_empty=True)
        claim_ids = references(transition.get("claim_ids"), claims, "transition claims", allow_empty=True)
        locations = transition.get("source_locations")
        if not isinstance(locations, list) or len(locations) > 50:
            raise InputError("Transition source_locations must contain at most 50 objects")
        located_sources = set()
        for location in locations:
            if not isinstance(location, dict) or set(location) != {"source_id", "locator"}:
                raise InputError("Transition source locations need source_id and locator")
            source_id = location["source_id"]
            if not isinstance(source_id, str) or source_id not in sources or source_id in located_sources:
                raise InputError("Transition source locations must identify unique known sources")
            text(location["locator"], "transition source locator")
            located_sources.add(source_id)
        if located_sources != set(source_ids):
            raise InputError("Every transition source needs exactly one source locator")
        linked_sources = set()
        linked_unit_sets = []
        for claim_id in claim_ids:
            claim = claims[claim_id]
            if claim["species"] != transition["species"]:
                raise InputError(f"Transition {transition['id']} changes its claim species/model")
            if {from_stage, to_stage} - set(claim["stage_ids"]):
                raise InputError(f"Transition {transition['id']} extends its claim stage coverage")
            linked_sources.update(claim["source_ids"])
            linked_unit_sets.append(set(unit_ids(claim.get("unit_ids", []),
                                               f"claim {claim_id} unit_ids")))
        if linked_sources != set(source_ids):
            raise InputError("Transition source IDs must match the sources cited by its linked claims")
        if transition_units:
            if not linked_unit_sets:
                raise InputError("Transition unit IDs need linked claims")
            common_claim_units = set.intersection(*linked_unit_sets)
            if not set(transition_units) <= common_claim_units:
                raise InputError("Transition unit IDs must be present in every linked claim")
        for source_id in source_ids:
            source = sources[source_id]
            if source["species"] != transition["species"]:
                raise InputError(f"Transition {transition['id']} changes its source species/model")
            if {from_stage, to_stage} - set(source["stage_ids"]):
                raise InputError(f"Transition {transition['id']} extends its source stage coverage")
        if continuity in {"demonstrated", "contradicted"}:
            if not source_ids or not claim_ids:
                raise InputError("Reported transition continuity needs source-linked claims")
            if any(sources[item]["kind"] not in MEASURED_SOURCE_KINDS for item in source_ids):
                raise InputError(
                    "Non-measured source classes (announcements, press, preprints, conference abstracts/posters, "
                    "regulator/governance discussions, repository candidates) cannot establish transition continuity"
                )
            if any(claims[item]["status"] != "source_reported" for item in claim_ids):
                raise InputError("Reported transition continuity needs source_reported claims")
    return ledger


def _build_atlas_summary(ledger: dict) -> dict:
    sources = ledger["sources"]
    stages = ledger["stages"]
    transitions = ledger["transitions"]
    claims = ledger["claims"]

    kind_counts: dict[str, int] = {}
    tier_counts: dict[str, int] = {}
    species_counts: dict[str, int] = {}
    stage_counts: dict[str, int] = {stage["id"]: 0 for stage in stages}
    measured_count = 0

    for source in sources:
        kind = source["kind"]
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        if kind in MEASURED_SOURCE_KINDS:
            measured_count += 1
        tier = source.get("review_tier", "unspecified")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        sp_group = classify_species_group(source["species"])
        species_counts[sp_group] = species_counts.get(sp_group, 0) + 1
        for sid in source["stage_ids"]:
            if sid in stage_counts:
                stage_counts[sid] += 1

    human_transitions = [t for t in transitions if t["species"] == "human"]
    all_human_unreported = bool(human_transitions) and all(
        t["continuity_state"] == "not_reported" for t in human_transitions
    )
    protected_unestablished = all(
        claim["status"] in {"unassessed", "undemonstrated"}
        for claim in claims
        if claim["id"] in PROTECTED_CLAIMS
    )
    return {
        "source_count": len(sources),
        "measured_source_count": measured_count,
        "non_measured_source_count": len(sources) - measured_count,
        "source_kind_counts": dict(sorted(kind_counts.items())),
        "review_tier_counts": dict(sorted(tier_counts.items())),
        "species_group_counts": dict(sorted(species_counts.items())),
        "stage_source_counts": stage_counts,
        "human_transitions_total": len(human_transitions),
        "all_human_transitions_not_reported": all_human_unreported,
        "protected_claims_unestablished": protected_unestablished,
        "human_unbridged_chasm": {
            "from_boundary": "Week 3 (post-Day-14 human in-vitro embryo/interface stop)",
            "to_boundary": "Week 22 (human periviable NICU floor; no ex-utero human support)",
            "living_ex_utero_human_support_sources_in_chasm": 0,
            "non_support_observational_snapshots_only": [
                "Cross-sectional human yolk-sac multiomics (Goh 2023, CS15-CS18)",
                "In-utero first-trimester umbilical-vein Doppler (Machrafi 2026, 11-14 wk)",
            ],
        },
    }


def render_atlas_svg(ledger: dict) -> str:
    """Render a deterministic, offline Species x Stage Coverage & Failure-Wall Atlas SVG."""
    stages = ledger["stages"]
    sources = ledger["sources"]
    transitions = ledger["transitions"]
    claims_by_id = {c["id"]: c for c in ledger["claims"]}
    summary = _build_atlas_summary(ledger)

    # Order species rows: canonical 5 groups present in ledger + any extra custom species sorted.
    present_groups = {classify_species_group(s["species"]) for s in sources}
    species_rows = [g for g in SPECIES_GROUP_ORDER if g in present_groups]
    extra_groups = sorted(present_groups - set(SPECIES_GROUP_ORDER))
    species_rows.extend(extra_groups)

    # Build (species_group, stage_id) -> list[source]
    matrix: dict[tuple[str, str], list[dict]] = {
        (sp, st["id"]): [] for sp in species_rows for st in stages
    }
    sources_by_species: dict[str, list[dict]] = {sp: [] for sp in species_rows}
    for source in sources:
        sp = classify_species_group(source["species"])
        sources_by_species[sp].append(source)
        for sid in source["stage_ids"]:
            if (sp, sid) in matrix:
                matrix[(sp, sid)].append(source)

    # Layout geometry (pixels)
    margin_x = 24
    species_col_w = 192
    stage_col_w = 186
    wall_col_w = 270
    col_gap = 8
    n_stages = len(stages)
    total_w = margin_x * 2 + species_col_w + n_stages * (stage_col_w + col_gap) + wall_col_w + col_gap

    header_h = 114
    legend_h = 84
    col_header_h = 56
    chasm_banner_h = 46 if "Human (Homo sapiens)" in species_rows else 0

    pill_h = 20
    pill_gap = 4
    cell_top_pad = 30
    cell_bottom_pad = 12

    row_heights: dict[str, int] = {}
    for sp in species_rows:
        max_items = max((len(matrix[(sp, st["id"])]) for st in stages), default=0)
        needed = cell_top_pad + max(1, max_items) * (pill_h + pill_gap) + cell_bottom_pad
        row_heights[sp] = max(110, needed)

    row_gap = 10
    grid_top = header_h + legend_h + col_header_h
    grid_body_h = sum(row_heights[sp] + row_gap for sp in species_rows) + chasm_banner_h
    trans_strip_h = 92
    footer_h = 74
    total_h = grid_top + grid_body_h + 18 + trans_strip_h + footer_h

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {total_h}" '
            f'width="{total_w}" height="{total_h}" role="img" '
            f'aria-label="Species by Stage Coverage and Failure-Wall Atlas">'
        ),
        "<defs>",
        (
            '<pattern id="undemonstrated-hatch" width="10" height="10" '
            'patternTransform="rotate(45 0 0)" patternUnits="userSpaceOnUse">'
            '<rect width="10" height="10" fill="#fff5f5"/>'
            '<line x1="0" y1="0" x2="0" y2="10" stroke="#f5c2c7" stroke-width="2"/>'
            "</pattern>"
        ),
        (
            '<pattern id="chasm-hatch" width="12" height="12" '
            'patternTransform="rotate(-45 0 0)" patternUnits="userSpaceOnUse">'
            '<rect width="12" height="12" fill="#fff3cd"/>'
            '<line x1="0" y1="0" x2="0" y2="12" stroke="#f0ad4e" stroke-width="2"/>'
            "</pattern>"
        ),
        "</defs>",
        f'<rect x="0" y="0" width="{total_w}" height="{total_h}" fill="#f8f9fb"/>',
        # Header banner
        f'<rect x="{margin_x}" y="16" width="{total_w - 2 * margin_x}" height="{header_h - 24}" rx="10" fill="#132238"/>',
        (
            f'<text x="{margin_x + 20}" y="48" font-family="sans-serif" font-size="21" '
            f'font-weight="bold" fill="#ffffff">Species × Stage Coverage &amp; Failure-Wall Atlas</text>'
        ),
        (
            f'<text x="{margin_x + 20}" y="72" font-family="sans-serif" font-size="12.5" fill="#d7e3f4">'
            f'Reviewed ledger ({escape(ledger["reviewed_on"])}): {summary["source_count"]} sources '
            f'({summary["measured_source_count"]} peer-reviewed measured, '
            f'{summary["non_measured_source_count"]} preliminary/announcement/press/governance/repository) | '
            f'Human transitions: 0/{summary["human_transitions_total"]} demonstrated | '
            f'Complete human gestation: UNDEMONSTRATED</text>'
        ),
        (
            f'<text x="{margin_x + 20}" y="92" font-family="sans-serif" font-size="11.5" fill="#ffcf70">'
            f'Scientific honesty boundary: species, stages, and source classes are never pooled or concatenated; '
            f'no readiness score, clinical setpoint, or biological validation is asserted.</text>'
        ),
    ]

    # Legend strip
    legend_y = header_h
    parts.append(
        f'<rect x="{margin_x}" y="{legend_y}" width="{total_w - 2 * margin_x}" '
        f'height="{legend_h - 10}" rx="8" fill="#ffffff" stroke="#d5dde8"/>'
    )
    tier_parts = [f"{tier}: {cnt}" for tier, cnt in sorted(summary["review_tier_counts"].items())]
    parts.append(
        f'<text x="{margin_x + 14}" y="{legend_y + 18}" font-family="sans-serif" font-size="11.5" '
        f'font-weight="bold" fill="#1f2937">Source Class Legend (solid border = peer-reviewed measured; '
        f'dashed border = non-measured / announcement / preprint / poster / governance / repository)  •  '
        f'Review tiers: {escape(" | ".join(tier_parts))}</text>'
    )
    active_kinds = [k for k in _SOURCE_KIND_STYLE if k in summary["source_kind_counts"]]
    if not active_kinds:
        active_kinds = list(_SOURCE_KIND_STYLE)[:5]
    lx = margin_x + 14
    ly = legend_y + 28
    for idx, kind in enumerate(active_kinds):
        fill, stroke, dash, label = _SOURCE_KIND_STYLE[kind]
        cnt = summary["source_kind_counts"].get(kind, 0)
        chip_text = f"{label} ({cnt})"
        chip_w = max(130, len(chip_text) * 6 + 20)
        if lx + chip_w > total_w - margin_x - 12:
            lx = margin_x + 14
            ly += 22
        parts.append(
            f'<rect x="{lx}" y="{ly}" width="{chip_w}" height="18" rx="4" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.3" stroke-dasharray="{dash}"/>'
        )
        parts.append(
            f'<text x="{lx + 7}" y="{ly + 12.5}" font-family="sans-serif" font-size="10.5" '
            f'fill="#1f2937">{escape(chip_text)}</text>'
        )
        lx += chip_w + 8

    # Column headers
    col_y = header_h + legend_h
    parts.append(
        f'<rect x="{margin_x}" y="{col_y}" width="{species_col_w}" height="{col_header_h - 6}" '
        f'rx="6" fill="#243b53"/>'
    )
    parts.append(
        f'<text x="{margin_x + species_col_w // 2}" y="{col_y + 29}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="12.5" font-weight="bold" fill="#ffffff">Species / Model Group</text>'
    )
    stage_x_map: dict[str, int] = {}
    cur_x = margin_x + species_col_w + col_gap
    for stage in stages:
        sid = stage["id"]
        stage_x_map[sid] = cur_x
        is_complete = sid == "complete-gestation"
        bg = "#842029" if is_complete else "#243b53"
        parts.append(
            f'<rect x="{cur_x}" y="{col_y}" width="{stage_col_w}" height="{col_header_h - 6}" '
            f'rx="6" fill="{bg}"/>'
        )
        wrapped = _wrap_text(stage["label"], 22, 2)
        base_y = col_y + (20 if len(wrapped) == 2 else 28)
        for line_i, line_txt in enumerate(wrapped):
            parts.append(
                f'<text x="{cur_x + stage_col_w // 2}" y="{base_y + line_i * 14}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#ffffff">{escape(line_txt)}</text>'
            )
        cur_x += stage_col_w + col_gap

    wall_x = cur_x
    parts.append(
        f'<rect x="{wall_x}" y="{col_y}" width="{wall_col_w}" height="{col_header_h - 6}" '
        f'rx="6" fill="#4a1d1f"/>'
    )
    parts.append(
        f'<text x="{wall_x + wall_col_w // 2}" y="{col_y + 29}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="12" font-weight="bold" fill="#ffffff">Key Attrition &amp; Failure Walls</text>'
    )

    # Species rows
    cur_y = grid_top
    for sp in species_rows:
        rh = row_heights[sp]
        sp_sources = sources_by_species[sp]
        sp_measured = sum(1 for s in sp_sources if s["kind"] in MEASURED_SOURCE_KINDS)
        sp_non = len(sp_sources) - sp_measured
        is_human = sp == "Human (Homo sapiens)"

        # Species label cell
        parts.append(
            f'<rect x="{margin_x}" y="{cur_y}" width="{species_col_w}" height="{rh}" rx="6" '
            f'fill="{"#edf2f7" if is_human else "#ffffff"}" stroke="{"#132238" if is_human else "#cbd5e1"}" '
            f'stroke-width="{"1.8" if is_human else "1.1"}"/>'
        )
        sp_lines = _wrap_text(sp, 22, 2)
        for idx, line_txt in enumerate(sp_lines):
            parts.append(
                f'<text x="{margin_x + 12}" y="{cur_y + 24 + idx * 16}" font-family="sans-serif" '
                f'font-size="12.5" font-weight="bold" fill="#132238">{escape(line_txt)}</text>'
            )
        parts.append(
            f'<text x="{margin_x + 12}" y="{cur_y + 62}" font-family="sans-serif" font-size="11" '
            f'fill="#334e68">{len(sp_sources)} source(s) total</text>'
        )
        parts.append(
            f'<text x="{margin_x + 12}" y="{cur_y + 78}" font-family="sans-serif" font-size="10.5" '
            f'fill="#486581">{sp_measured} measured / {sp_non} non-measured</text>'
        )

        # Stage cells
        for stage in stages:
            sid = stage["id"]
            cx = stage_x_map[sid]
            cell_sources = matrix[(sp, sid)]
            is_complete = sid == "complete-gestation"
            if is_complete:
                parts.append(
                    f'<rect x="{cx}" y="{cur_y}" width="{stage_col_w}" height="{rh}" rx="6" '
                    f'fill="url(#undemonstrated-hatch)" stroke="#dc3545" stroke-width="1.4"/>'
                )
                parts.append(
                    f'<text x="{cx + stage_col_w // 2}" y="{cur_y + rh // 2 - 4}" text-anchor="middle" '
                    f'font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#842029">0 sources</text>'
                )
                parts.append(
                    f'<text x="{cx + stage_col_w // 2}" y="{cur_y + rh // 2 + 12}" text-anchor="middle" '
                    f'font-family="sans-serif" font-size="10.5" fill="#842029">UNDEMONSTRATED</text>'
                )
                continue

            bg_fill = "#ffffff" if cell_sources else "#f4f6f9"
            border = "#9fb3c8" if cell_sources else "#dde3ec"
            parts.append(
                f'<rect x="{cx}" y="{cur_y}" width="{stage_col_w}" height="{rh}" rx="6" '
                f'fill="{bg_fill}" stroke="{border}" stroke-width="1"/>'
            )
            if not cell_sources:
                parts.append(
                    f'<text x="{cx + stage_col_w // 2}" y="{cur_y + rh // 2 + 4}" text-anchor="middle" '
                    f'font-family="sans-serif" font-size="10.5" fill="#829ab1">No reviewed source</text>'
                )
                continue

            c_meas = sum(1 for s in cell_sources if s["kind"] in MEASURED_SOURCE_KINDS)
            c_non = len(cell_sources) - c_meas
            badge = f"{len(cell_sources)} ({c_meas}M / {c_non}N)"
            parts.append(
                f'<text x="{cx + 8}" y="{cur_y + 18}" font-family="sans-serif" font-size="10.5" '
                f'font-weight="bold" fill="#334e68">{escape(badge)}</text>'
            )
            py = cur_y + cell_top_pad
            for src in cell_sources:
                s_fill, s_stroke, s_dash, s_kind_label = _SOURCE_KIND_STYLE[src["kind"]]
                tier = src.get("review_tier", "unspecified")
                short_lbl = _short_source_label(src)
                tooltip = (
                    f"{src['title']} | {s_kind_label} | review_tier: {tier} | "
                    f"Interval: {src['interval']} | Boundary: {src['boundary']}"
                )
                parts.append(f'<g data-source-id="{escape(src["id"])}" data-stage-id="{escape(sid)}">')
                parts.append(f"<title>{escape(tooltip)}</title>")
                parts.append(
                    f'<rect x="{cx + 6}" y="{py}" width="{stage_col_w - 12}" height="{pill_h}" rx="4" '
                    f'fill="{s_fill}" stroke="{s_stroke}" stroke-width="1.15" stroke-dasharray="{s_dash}"/>'
                )
                parts.append(
                    f'<text x="{cx + 12}" y="{py + 13.5}" font-family="sans-serif" font-size="10" '
                    f'fill="#102a43">{escape(short_lbl)}</text>'
                )
                parts.append("</g>")
                py += pill_h + pill_gap

        # Failure-wall column cell
        wall_text = _SPECIES_FAILURE_WALL_DEFAULTS.get(sp)
        if not wall_text:
            wall_bits = [s.get("failure_wall") or s["boundary"] for s in sp_sources[:3]]
            wall_text = "; ".join(wall_bits)
        parts.append(
            f'<rect x="{wall_x}" y="{cur_y}" width="{wall_col_w}" height="{rh}" rx="6" '
            f'fill="#fff9f6" stroke="#e2a898" stroke-width="1.2"/>'
        )
        max_wall_lines = max(4, (rh - 24) // 14)
        for idx, line_txt in enumerate(_wrap_text(wall_text, 40, max_wall_lines)):
            parts.append(
                f'<text x="{wall_x + 10}" y="{cur_y + 22 + idx * 14}" font-family="sans-serif" '
                f'font-size="10.5" fill="#5c2018">{escape(line_txt)}</text>'
            )

        cur_y += rh + row_gap

        # Immediately under the Human row, render the explicit Unbridged Human Week 3 -> Week 22 Chasm callout.
        if is_human:
            parts.append(
                f'<rect x="{margin_x}" y="{cur_y}" width="{total_w - 2 * margin_x}" '
                f'height="{chasm_banner_h - 6}" rx="6" fill="url(#chasm-hatch)" '
                f'stroke="#b45309" stroke-width="1.8"/>'
            )
            parts.append(
                f'<text x="{margin_x + 16}" y="{cur_y + 17}" font-family="sans-serif" font-size="12" '
                f'font-weight="bold" fill="#78350f">'
                f'UNBRIDGED HUMAN CHASM — Week 3 (Day-14 in-vitro stop) → Week 22 (periviable NICU floor): '
                f'0 living ex-utero human support studies</text>'
            )
            parts.append(
                f'<text x="{margin_x + 16}" y="{cur_y + 32}" font-family="sans-serif" font-size="10.5" '
                f'fill="#78350f">Goh 2023 (CS15–CS18 fixed tissue multiomics) and Machrafi 2026 '
                f'(11–14 wk in-utero Doppler) are non-support observational snapshots only; term ex-vivo '
                f'perfusions (37–40 wk) run 1.5–5 h bench assays.</text>'
            )
            cur_y += chasm_banner_h

    # Human stage-transition strip
    trans_y = cur_y + 10
    parts.append(
        f'<rect x="{margin_x}" y="{trans_y}" width="{total_w - 2 * margin_x}" height="{trans_strip_h}" '
        f'rx="8" fill="#ffffff" stroke="#cbd5e1"/>'
    )
    parts.append(
        f'<text x="{margin_x + 14}" y="{trans_y + 20}" font-family="sans-serif" font-size="12" '
        f'font-weight="bold" fill="#132238">Same-Unit Stage Continuity Transitions '
        f'(all {len(transitions)} edges tracked explicitly — never interpolated across studies or species)</text>'
    )
    if transitions:
        box_gap = 10
        avail_w = total_w - 2 * margin_x - 28 - box_gap * (len(transitions) - 1)
        box_w = max(140, avail_w // len(transitions))
        tx = margin_x + 14
        for tr in transitions:
            state = tr["continuity_state"]
            tr_fill = "#fff5f5" if state == "not_reported" else "#edf7eb"
            tr_stroke = "#c92a2a" if state == "not_reported" else "#2e6b2e"
            parts.append(
                f'<rect x="{tx}" y="{trans_y + 30}" width="{box_w}" height="52" rx="5" '
                f'fill="{tr_fill}" stroke="{tr_stroke}" stroke-width="1.2"/>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{trans_y + 46}" font-family="sans-serif" font-size="10.5" '
                f'font-weight="bold" fill="#132238">{escape(tr["id"])}</text>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{trans_y + 61}" font-family="sans-serif" font-size="10" '
                f'fill="#7a1f1f">species: {escape(tr["species"])} | state: {escape(state)}</text>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{trans_y + 74}" font-family="sans-serif" font-size="9.5" '
                f'fill="#486581">linked units: {len(tr["unit_ids"])} | sources: {len(tr["source_ids"])}</text>'
            )
            tx += box_w + box_gap

    # Protected claims footer
    foot_y = trans_y + trans_strip_h + 12
    protected_bits = [
        f"{cid}: {claims_by_id[cid]['status']}"
        for cid in sorted(PROTECTED_CLAIMS)
        if cid in claims_by_id
    ]
    parts.append(
        f'<rect x="{margin_x}" y="{foot_y}" width="{total_w - 2 * margin_x}" height="52" '
        f'rx="8" fill="#f1f5f9" stroke="#cbd5e1"/>'
    )
    parts.append(
        f'<text x="{margin_x + 14}" y="{foot_y + 20}" font-family="sans-serif" font-size="11.5" '
        f'font-weight="bold" fill="#132238">Protected Gaps Preserved: {escape("  •  ".join(protected_bits))}</text>'
    )
    parts.append(
        f'<text x="{margin_x + 14}" y="{foot_y + 39}" font-family="sans-serif" font-size="10.5" '
        f'fill="#475569">Generated offline by wombmodels evidence-report (pure Python stdlib, zero network calls). '
        f'Bounded ledger only — absence of a record is not proof of absence; biological gates remain unadvanced.</text>'
    )
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def render_atlas_html(ledger: dict, svg: str) -> str:
    """Render a self-contained offline HTML5 Gestation Coverage & Failure-Wall Atlas (zero external fetches)."""
    summary = _build_atlas_summary(ledger)
    stages = ledger["stages"]
    stage_labels = {st["id"]: st["label"] for st in stages}
    svg_body = svg.split("\n", 1)[1] if svg.startswith("<?xml") else svg

    present_groups = {classify_species_group(s["species"]) for s in ledger["sources"]}
    species_options = [g for g in SPECIES_GROUP_ORDER if g in present_groups] + sorted(
        present_groups - set(SPECIES_GROUP_ORDER)
    )
    kind_options = sorted(summary["source_kind_counts"])
    tier_options = sorted(summary["review_tier_counts"])

    row_html: list[str] = []
    for idx, src in enumerate(ledger["sources"], 1):
        sp_group = classify_species_group(src["species"])
        kind = src["kind"]
        fill, stroke, _, kind_label = _SOURCE_KIND_STYLE[kind]
        measured_flag = "measured" if kind in MEASURED_SOURCE_KINDS else "non_measured"
        tier = src.get("review_tier", "unspecified")
        md_row = src.get("evidence_md_row", idx)
        stage_ids_str = ",".join(src["stage_ids"])
        stage_badges = " ".join(
            f'<span class="stage-tag">{escape(stage_labels.get(sid, sid))}</span>'
            for sid in src["stage_ids"]
        )
        display_ref = _display_url_without_scheme(src["url"])
        wall_note = src.get("failure_wall", "")
        wall_block = (
            f'<div class="wall-callout"><strong>Failure / attrition wall:</strong> {escape(wall_note)}</div>'
            if wall_note
            else ""
        )
        row_html.append(
            f'<tr data-species="{escape(sp_group)}" data-kind="{escape(kind)}" '
            f'data-tier="{escape(tier)}" data-stages="{escape(stage_ids_str)}" '
            f'data-measured="{measured_flag}">'
            f'<td class="num">{md_row}</td>'
            f'<td><strong>{escape(src["title"])}</strong>'
            f'<div class="meta-id"><code>{escape(src["id"])}</code> · <code class="ref">{escape(display_ref)}</code></div></td>'
            f'<td><div>{escape(sp_group)}</div><div class="sub">{escape(src["species"])}</div></td>'
            f'<td>{stage_badges}</td>'
            f'<td><span class="kind-pill" style="background:{fill};border-color:{stroke}">{escape(kind_label)}</span>'
            f'<div class="tier-pill">{escape(tier)}</div></td>'
            f'<td>{escape(src["interval"])}</td>'
            f'<td>{wall_block}<div>{escape(src["boundary"])}</div></td>'
            "</tr>"
        )

    transition_rows_html = []
    for tr in ledger["transitions"]:
        transition_rows_html.append(
            "<tr>"
            f'<td><code>{escape(tr["id"])}</code></td>'
            f'<td>{escape(stage_labels.get(tr["from_stage_id"], tr["from_stage_id"]))} → '
            f'{escape(stage_labels.get(tr["to_stage_id"], tr["to_stage_id"]))}</td>'
            f'<td>{escape(tr["species"])}</td>'
            f'<td><span class="gap-badge">{escape(tr["continuity_state"])}</span></td>'
            f'<td>{len(tr["unit_ids"])}</td>'
            f'<td>{escape(tr["boundary"])}</td>'
            "</tr>"
        )

    protected_rows_html = []
    for claim in ledger["claims"]:
        if claim["id"] in PROTECTED_CLAIMS:
            protected_rows_html.append(
                "<tr>"
                f'<td><code>{escape(claim["id"])}</code></td>'
                f'<td><span class="gap-badge">{escape(claim["status"])}</span></td>'
                f'<td>{escape(claim["text"])}</td>'
                f'<td>{escape(claim["boundary"])}</td>'
                "</tr>"
            )

    species_opts_html = "".join(f'<option value="{escape(sp)}">{escape(sp)}</option>' for sp in species_options)
    stage_opts_html = "".join(f'<option value="{escape(st["id"])}">{escape(st["label"])}</option>' for st in stages)
    kind_opts_html = "".join(
        f'<option value="{escape(k)}">{escape(_SOURCE_KIND_STYLE[k][3])} ({summary["source_kind_counts"][k]})</option>'
        for k in kind_options
    )
    tier_opts_html = "".join(
        f'<option value="{escape(t)}">{escape(t)} ({summary["review_tier_counts"][t]})</option>'
        for t in tier_options
    )

    tier_summary = "; ".join(f"{k}: {v}" for k, v in sorted(summary["review_tier_counts"].items()))

    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<meta http-equiv="Content-Security-Policy" '
        'content="default-src \'none\'; style-src \'unsafe-inline\'; script-src \'unsafe-inline\'; img-src data:;">\n'
        "<title>Species × Stage Coverage &amp; Failure-Wall Atlas</title>\n"
        "<style>\n"
        "*{box-sizing:border-box}"
        "body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;"
        "margin:0;padding:24px;background:#f8f9fb;color:#102a43;line-height:1.45}"
        ".wrap{max-width:1760px;margin:0 auto}"
        ".hero{background:#132238;color:#fff;padding:20px 24px;border-radius:10px;margin-bottom:16px}"
        ".hero h1{margin:0 0 8px 0;font-size:1.5rem}"
        ".hero p{margin:4px 0;font-size:.92rem;color:#d7e3f4}"
        ".hero .warn{color:#ffcf70;font-weight:600}"
        ".kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(210px,1fr));gap:12px;margin-bottom:16px}"
        ".kpi{background:#fff;border:1px solid #d5dde8;border-radius:8px;padding:12px 14px}"
        ".kpi .val{font-size:1.35rem;font-weight:700;color:#132238}"
        ".kpi .lbl{font-size:.82rem;color:#486581;margin-top:2px}"
        ".kpi.alert{background:#fff5f5;border-color:#f5c2c7}.kpi.alert .val{color:#842029}"
        ".kpi.chasm{background:#fff8e6;border-color:#f0ad4e}.kpi.chasm .val{color:#78350f}"
        ".svg-card{background:#fff;border:1px solid #d5dde8;border-radius:10px;padding:12px;margin-bottom:18px;overflow-x:auto}"
        ".svg-card svg{display:block;max-width:100%;height:auto}"
        ".panel{background:#fff;border:1px solid #d5dde8;border-radius:10px;padding:16px;margin-bottom:18px}"
        ".panel h2{margin:0 0 10px 0;font-size:1.15rem;color:#132238}"
        ".filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}"
        ".filters select,.filters input{padding:6px 10px;border:1px solid #bcccdc;border-radius:6px;font-size:.88rem;background:#fff}"
        ".filters button{padding:6px 12px;border:1px solid #334e68;border-radius:6px;background:#243b53;color:#fff;cursor:pointer;font-size:.86rem}"
        ".count-note{font-size:.88rem;color:#334e68;font-weight:600;margin-left:auto}"
        "table{width:100%;border-collapse:collapse;font-size:.84rem}"
        "th,td{border:1px solid #dce3ec;padding:8px 9px;vertical-align:top;text-align:left}"
        "th{background:#f0f4f8;color:#102a43;font-weight:700;position:sticky;top:0}"
        "td.num{text-align:right;font-variant-numeric:tabular-nums;color:#486581;width:36px}"
        ".meta-id{margin-top:4px;font-size:.76rem;color:#486581;word-break:break-all}"
        ".sub{font-size:.78rem;color:#486581;margin-top:3px}"
        ".stage-tag{display:inline-block;background:#eef2f7;border:1px solid #cbd5e1;border-radius:4px;padding:2px 6px;margin:1px 2px;font-size:.75rem}"
        ".kind-pill{display:inline-block;border:1.5px solid #486581;border-radius:4px;padding:2px 7px;font-size:.76rem;font-weight:600}"
        ".tier-pill{margin-top:4px;font-size:.74rem;color:#486581;font-family:monospace}"
        ".wall-callout{background:#fff5f2;border-left:3px solid #c92a2a;padding:4px 7px;margin-bottom:5px;font-size:.8rem;color:#5c2018}"
        ".gap-badge{display:inline-block;background:#fff5f5;border:1px solid #dc3545;color:#842029;border-radius:4px;padding:2px 7px;font-weight:700;font-size:.78rem}"
        "code{background:#f0f4f8;padding:1px 4px;border-radius:3px;font-size:.78rem}"
        ".footer{font-size:.82rem;color:#486581;margin-top:8px}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="wrap">\n'
        '<div class="hero">\n'
        "<h1>Gestation Coverage &amp; Failure-Wall Atlas</h1>\n"
        f'<p>Reviewed ledger date: <strong>{escape(ledger["reviewed_on"])}</strong> · '
        f'Scope: {escape(ledger["scope"])}</p>\n'
        '<p class="warn">Offline pure-stdlib artifact (zero external network fetches). '
        'Species, developmental intervals, and source classes remain strictly separated; '
        'no readiness score, clinical setpoint, or complete human gestation capability is asserted.</p>\n'
        "</div>\n"
        '<div class="kpis">\n'
        f'<div class="kpi"><div class="val">{summary["source_count"]}</div><div class="lbl">Reviewed ledger sources</div></div>\n'
        f'<div class="kpi"><div class="val">{summary["measured_source_count"]} / {summary["non_measured_source_count"]}</div>'
        '<div class="lbl">Peer-reviewed measured vs non-measured / announcement / governance</div></div>\n'
        f'<div class="kpi"><div class="val">{escape(tier_summary)}</div><div class="lbl">Review-tier distribution</div></div>\n'
        '<div class="kpi chasm"><div class="val">Week 3 → Week 22</div>'
        '<div class="lbl">Unbridged Human Chasm (0 living ex-utero human support studies)</div></div>\n'
        f'<div class="kpi alert"><div class="val">0 / {summary["human_transitions_total"]}</div>'
        '<div class="lbl">Demonstrated human stage transitions (all not_reported)</div></div>\n'
        '<div class="kpi alert"><div class="val">0 / 3</div>'
        '<div class="lbl">Protected claims demonstrated (gestation / surrogacy / defects)</div></div>\n'
        "</div>\n"
        '<div class="svg-card">\n'
        f"{svg_body}"
        "</div>\n"
        '<div class="panel">\n'
        "<h2>Reviewed Sources, Stage Coverage &amp; Failure Boundaries</h2>\n"
        '<div class="filters">\n'
        '<select id="f-species" aria-label="Filter by species"><option value="">All species groups</option>'
        f"{species_opts_html}</select>\n"
        '<select id="f-stage" aria-label="Filter by stage"><option value="">All developmental stages</option>'
        f"{stage_opts_html}</select>\n"
        '<select id="f-kind" aria-label="Filter by source class"><option value="">All source classes</option>'
        f"{kind_opts_html}</select>\n"
        '<select id="f-tier" aria-label="Filter by review tier"><option value="">All review tiers</option>'
        f"{tier_opts_html}</select>\n"
        '<input id="f-search" type="search" placeholder="Search title, ID, interval, boundary…">\n'
        '<button type="button" id="f-reset">Reset</button>\n'
        f'<span class="count-note" id="f-count">Showing {summary["source_count"]} of {summary["source_count"]} sources</span>\n'
        "</div>\n"
        '<div style="overflow-x:auto">\n'
        '<table id="sources-table">\n'
        "<thead><tr><th>#</th><th>Source &amp; Reference</th><th>Species / Model</th>"
        "<th>Stages Covered</th><th>Source Class &amp; Review Tier</th>"
        "<th>Reported Interval</th><th>Failure / Attrition Boundary</th></tr></thead>\n"
        "<tbody>\n"
        + "\n".join(row_html)
        + "\n</tbody>\n</table>\n</div>\n</div>\n"
        '<div class="panel">\n'
        "<h2>Human Stage Transitions (Same-Unit Continuity Ledger)</h2>\n"
        "<table><thead><tr><th>Transition ID</th><th>Edge</th><th>Species</th>"
        "<th>Continuity State</th><th>Linked Units</th><th>Boundary</th></tr></thead><tbody>\n"
        + "\n".join(transition_rows_html)
        + "\n</tbody></table>\n</div>\n"
        '<div class="panel">\n'
        "<h2>Protected Claims (Unassessed / Undemonstrated Gaps)</h2>\n"
        "<table><thead><tr><th>Claim ID</th><th>Status</th><th>Statement</th><th>Boundary</th></tr></thead><tbody>\n"
        + "\n".join(protected_rows_html)
        + "\n</tbody></table>\n</div>\n"
        '<p class="footer">Generated offline by <code>wombmodels evidence-report</code>. '
        'Full clickable URLs remain in <code>sources.csv</code>, <code>evidence_report.json</code>, and <code>REPORT.md</code>; '
        'this standalone HTML enforces a strict zero-network Content-Security-Policy.</p>\n'
        "</div>\n"
        "<script>\n"
        "(function(){\n"
        "  var sp=document.getElementById('f-species'), st=document.getElementById('f-stage'),\n"
        "      kd=document.getElementById('f-kind'), tr=document.getElementById('f-tier'),\n"
        "      q=document.getElementById('f-search'), rst=document.getElementById('f-reset'),\n"
        "      cnt=document.getElementById('f-count'),\n"
        "      rows=Array.prototype.slice.call(document.querySelectorAll('#sources-table tbody tr'));\n"
        "  function apply(){\n"
        "    var sv=sp.value, stv=st.value, kv=kd.value, tv=tr.value, qv=q.value.trim().toLowerCase(), shown=0;\n"
        "    rows.forEach(function(r){\n"
        "      var ok=(!sv || r.getAttribute('data-species')===sv)\n"
        "        && (!stv || r.getAttribute('data-stages').split(',').indexOf(stv)!==-1)\n"
        "        && (!kv || r.getAttribute('data-kind')===kv)\n"
        "        && (!tv || r.getAttribute('data-tier')===tv)\n"
        "        && (!qv || r.textContent.toLowerCase().indexOf(qv)!==-1);\n"
        "      r.style.display=ok ? '' : 'none';\n"
        "      if(ok){shown++;}\n"
        "    });\n"
        "    cnt.textContent='Showing '+shown+' of '+rows.length+' sources';\n"
        "  }\n"
        "  [sp,st,kd,tr].forEach(function(el){el.addEventListener('change',apply);});\n"
        "  q.addEventListener('input',apply);\n"
        "  rst.addEventListener('click',function(){sp.value='';st.value='';kd.value='';tr.value='';q.value='';apply();});\n"
        "})();\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )


def evidence_report(ledger_path: Path, output: Path) -> dict:
    ledger, raw = read_json(ledger_path)
    validate_ledger(ledger)
    source_map = {item["id"]: item for item in ledger["sources"]}
    atlas_summary = _build_atlas_summary(ledger)
    source_rows = [
        {
            "source_id": item["id"],
            "evidence_md_row": "" if "evidence_md_row" not in item else item["evidence_md_row"],
            "title": item["title"],
            "kind": item["kind"],
            "measured_source_class": item["kind"] in MEASURED_SOURCE_KINDS,
            "review_tier": item.get("review_tier", ""),
            "species_group": classify_species_group(item["species"]),
            "species": item["species"],
            "stage_ids": ";".join(item["stage_ids"]),
            "interval": item["interval"],
            "interval_components": json.dumps(
                item.get("interval_components", []), ensure_ascii=False, sort_keys=True,
                separators=(",", ":")),
            "failure_wall": item.get("failure_wall", ""),
            "url": item["url"],
            "boundary": item["boundary"],
        }
        for item in ledger["sources"]
    ]
    claim_rows = [{"claim_id": item["id"], "status": item["status"],
                   "species": item["species"], "interval": item["interval"],
                   "unit_ids": ";".join(item.get("unit_ids", [])),
                   "interval_components": json.dumps(
                       item.get("interval_components", []), ensure_ascii=False, sort_keys=True,
                       separators=(",", ":")),
                   "stage_ids": ";".join(item["stage_ids"]),
                   "source_ids": ";".join(item["source_ids"]),
                   "source_kinds": ";".join(sorted({source_map[s]["kind"] for s in item["source_ids"]})),
                   "claim": item["text"], "boundary": item["boundary"]}
                  for item in ledger["claims"]]
    stage_rows = []
    for stage in ledger["stages"]:
        selected = [claim for claim in ledger["claims"] if stage["id"] in claim["stage_ids"]]
        for species in sorted({claim["species"] for claim in selected}) or ["no reviewed model"]:
            selected_species = [claim for claim in selected if claim["species"] == species]
            stage_rows.append({"stage_id": stage["id"], "stage": stage["label"], "species": species,
                               "claim_ids": ";".join(item["id"] for item in selected_species),
                               "statuses": ";".join(sorted({item["status"] for item in selected_species})),
                               "boundary": stage["boundary"]})
    requirement_rows = [{"requirement_id": item["id"], "requirement": item["text"],
                         "status": item["status"], "stage_ids": ";".join(item["stage_ids"]),
                         "claim_ids": ";".join(item["claim_ids"])} for item in ledger["requirements"]]
    transition_rows = [{"transition_id": item["id"], "from_stage_id": item["from_stage_id"],
                        "to_stage_id": item["to_stage_id"], "species": item["species"],
                        "continuity_state": item["continuity_state"],
                        "unit_ids": ";".join(item["unit_ids"]),
                        "source_ids": ";".join(item["source_ids"]),
                        "claim_ids": ";".join(item["claim_ids"]),
                        "source_locations": json.dumps(item["source_locations"], ensure_ascii=False,
                                                        sort_keys=True, separators=(",", ":")),
                        "required_observation": item["required_observation"],
                        "boundary": item["boundary"]} for item in ledger["transitions"]]
    report = {"schema_version": 1, "report_kind": "reviewed_evidence_map", "reviewed_on": ledger["reviewed_on"],
              "biological_assay_performed": False, "complete_human_gestation_demonstrated": False,
              "scope": ledger["scope"], "stages": ledger["stages"], "sources": ledger["sources"],
              "claims": ledger["claims"], "requirements": ledger["requirements"],
              "transitions": ledger["transitions"],
              "atlas_summary": atlas_summary,
              "limits": ["This bounded ledger is not a systematic review or evidence of absence.",
                         "Stage coverage is not a readiness score; different species and studies are not concatenated.",
                         "Publications, preprints, conference posters, regulator discussions, press reports and institutional announcements remain distinct."]}
    atlas_svg = render_atlas_svg(ledger)
    atlas_html = render_atlas_html(ledger, atlas_svg)
    lines = ["# Artificial gestation evidence map", "", f"Reviewed: {ledger['reviewed_on']}.", "",
             ledger["scope"], "", "Complete human gestation, surrogacy replacement and fewer congenital defects remain undemonstrated in this ledger.",
             "No biological assay was performed. This is a bounded reviewed-source ledger, not a systematic review.", "",
             "## Atlas & source summary", "",
             f"- Sources indexed: `{atlas_summary['source_count']}` (`{atlas_summary['measured_source_count']}` peer-reviewed measured, `{atlas_summary['non_measured_source_count']}` non-measured/preliminary/announcement/governance/repository).",
             f"- Review tiers: `{json.dumps(atlas_summary['review_tier_counts'], sort_keys=True)}`.",
             f"- Species groups: `{json.dumps(atlas_summary['species_group_counts'], sort_keys=True)}`.",
             "- Unbridged human chasm: Week 3 (post-Day-14 in-vitro stop) -> Week 22 (periviable NICU floor) with `0` living ex-utero human support studies.",
             "- Offline visual atlas outputs: `gestation_atlas.svg`, `gestation_atlas.html`, `sources.csv` (zero external network fetches).", ""]
    lines.extend(["## Stage transitions", "",
                  "Continuity is recorded only when a cited source and linked claim support the same transition. Unknown edges are not joined across species or studies.", ""])
    for transition in ledger["transitions"]:
        from_label = next(stage["label"] for stage in ledger["stages"] if stage["id"] == transition["from_stage_id"])
        to_label = next(stage["label"] for stage in ledger["stages"] if stage["id"] == transition["to_stage_id"])
        lines.extend([f"### {from_label} → {to_label}", "",
                      f"Continuity: {transition['continuity_state']}; model: {transition['species']}; source unit IDs: {', '.join(transition['unit_ids']) or 'not reported'}.", "",
                      f"Evidence needed: {transition['required_observation']}", "",
                      f"Boundary: {transition['boundary']}", ""])
        for location in transition["source_locations"]:
            source = source_map[location["source_id"]]
            lines.append(f"Source locator ({source['kind']}): [{source['title']}]({source['url']}) — {location['locator']}")
            lines.append("")
    for item in ledger["claims"]:
        lines.extend([f"## {item['id']}", "", f"Status: {item['status']}; model: {item['species']}; interval: {item['interval']}.",
                      "", item["text"], "", f"Boundary: {item['boundary']}", ""])
        for source_id in item["source_ids"]:
            source = source_map[source_id]
            lines.extend([f"Source ({source['kind']}): [{source['title']}]({source['url']}).", ""])
    files = {"input_ledger.json": raw, "evidence_report.json": json_bytes(report),
             "sources.csv": csv_bytes(list(source_rows[0]), source_rows),
             "claims.csv": csv_bytes(list(claim_rows[0]), claim_rows),
             "stage_map.csv": csv_bytes(list(stage_rows[0]), stage_rows),
             "requirements.csv": csv_bytes(list(requirement_rows[0]), requirement_rows),
             "transitions.csv": csv_bytes(list(transition_rows[0]), transition_rows),
             "gestation_atlas.svg": atlas_svg.encode("utf-8"),
             "gestation_atlas.html": atlas_html.encode("utf-8"),
             "REPORT.md": ("\n".join(lines) + "\n").encode("utf-8")}
    return publish_bundle(output, kind="reviewed_evidence_map", input_raw=raw, files=files,
                          metadata={"reviewed_on": ledger["reviewed_on"], "biological_assay_performed": False,
                                    "complete_human_gestation_demonstrated": False})
