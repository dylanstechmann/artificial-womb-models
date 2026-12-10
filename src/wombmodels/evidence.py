"""Validate evidence without pooling species, stages, or source classes."""
from __future__ import annotations

import html
import json
import math
import re
import textwrap
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from .artifacts import InputError, csv_bytes, json_bytes, publish_bundle, read_json, sha256

MAX_ATLAS_MATRIX_PILLS = 2_000
MAX_ATLAS_TOOLTIP_CHARS = 240
MAX_ATLAS_SVG_SPECIES = 20
MAX_ATLAS_SVG_STAGES = 20
MAX_ATLAS_SVG_TRANSITIONS = 40
MAX_ATLAS_HTML_CELL_CHARS = 600
MAX_ATLAS_OUTPUT_BYTES = 20_000_000


def escape(value: str) -> str:
    """Escape XML/SVG/HTML text and attribute values including quotes."""
    return html.escape(str(value), quote=True)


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

_SPECIES_OVINE_RE = re.compile(r"\b(?:ovine|sheep|lamb|ovis)\b")
_SPECIES_PORCINE_RE = re.compile(r"\b(?:pig|pigs|porcine|piglet|piglets|sus\s+scrofa)\b")
_SPECIES_CYNOMOLGUS_RE = re.compile(r"\b(?:cynomolgus|macaca|monkey|monkeys)\b")
_SPECIES_MOUSE_RE = re.compile(r"\b(?:mouse|mice|murine|mus\s+musculus)\b")
_SPECIES_HUMAN_RE = re.compile(r"\b(?:human|humans|homo\s+sapiens)\b")


def classify_species_group(species: str) -> str:
    """Group free-text species/model descriptors into canonical atlas bands using word boundaries."""
    lower = species.lower()
    if _SPECIES_OVINE_RE.search(lower):
        return "Sheep (Ovis aries)"
    if _SPECIES_PORCINE_RE.search(lower):
        return "Pig (Sus scrofa)"
    if _SPECIES_CYNOMOLGUS_RE.search(lower):
        return "Cynomolgus monkey (Macaca fascicularis)"
    if _SPECIES_MOUSE_RE.search(lower):
        return "Mouse (Mus musculus)"
    if _SPECIES_HUMAN_RE.search(lower):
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
    """Deterministic word-wrapper for SVG labels via stdlib ``textwrap.wrap``."""
    return (
        textwrap.wrap(
            value,
            width=max(4, width),
            max_lines=max(1, max_lines),
            placeholder="…",
            break_on_hyphens=False,
        )
        or [""]
    )


def _short_source_label(source: dict) -> str:
    """Compact deterministic O(n) label for one source pill inside an atlas cell."""
    title = source["title"]
    lparen = title.find("(")
    comma = title.find(",")
    label = ""
    if lparen > 0 and (comma == -1 or lparen < comma):
        rparen = title.find(")", lparen + 1)
        if rparen > lparen + 4:
            inside = title[lparen + 1 : rparen].strip()
            if len(inside) >= 4 and inside[:4].isascii() and inside[:4].isdigit():
                prefix = title[:lparen].strip()
                if prefix:
                    label = f"{prefix} ({inside})"
    if not label:
        label = title.split(",", 1)[0].strip()
    if len(label) > 26:
        label = label[:25].rstrip() + "…"
    return label


def _is_living_ex_utero_human_support_source(source: dict) -> bool:
    """Return True if a measured human clinical cohort source reports living support in partial-fetal-support."""
    if classify_species_group(source["species"]) != "Human (Homo sapiens)":
        return False
    if "partial-fetal-support" not in source["stage_ids"]:
        return False
    return source["kind"] == "peer_reviewed_human_clinical_cohort"


def _truncate_text(value: str, limit: int) -> str:
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 1)].rstrip() + "…"


def _summarize_species_failure_walls(
    sp: str,
    sp_sources: list[dict],
    summary: dict,
    short_labels: dict[str, str],
) -> str:
    """Synthesize a species row's failure-wall text strictly from ledger sources and live summary counts."""
    ordered = sorted(
        sp_sources,
        key=lambda s: (
            0 if s.get("failure_wall") else 1,
            0 if s["kind"] in MEASURED_SOURCE_KINDS else 1,
        ),
    )
    snippets: list[str] = []
    seen_notes: set[str] = set()
    for src in ordered:
        raw_note = (src.get("failure_wall") or src["boundary"]).strip()
        if not raw_note or raw_note in seen_notes:
            continue
        seen_notes.add(raw_note)
        if len(ordered) == 1:
            snippets.append(_truncate_text(raw_note, 220))
        else:
            clause = raw_note.split(";", 1)[0].strip()
            snippets.append(f"{short_labels[src['id']]}: {_truncate_text(clause, 72)}")
        if len(snippets) >= 3:
            break
    if sp == "Human (Homo sapiens)" and summary["human_transitions_total"] > 0:
        ht_demo = summary["human_transitions_demonstrated"]
        ht_total = summary["human_transitions_total"]
        ht_contra = summary["human_transitions_contradicted"]
        tr_note = f"{ht_demo}/{ht_total} human transitions demonstrated"
        if ht_contra:
            tr_note += f" ({ht_contra} contradicted)"
        snippets.append(tr_note)
    return "; ".join(snippets) if snippets else "No failure boundary recorded."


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
    seen_md_rows: set[int] = set()
    for stage in stages.values():
        text(stage.get("label"), "stage label")
        text(stage.get("boundary"), "stage boundary")
    for source in sources.values():
        for field in ("title", "species", "interval", "boundary"):
            text(source.get(field), f"source {field}")
        if not isinstance(source.get("kind"), str) or source["kind"] not in SOURCE_KINDS:
            raise InputError(
                f"Unknown source kind on {source['id']}: {source.get('kind')!r} "
                f"(expected one of {sorted(SOURCE_KINDS)})"
            )
        if "review_tier" in source:
            validate_review_tier(source["review_tier"], f"source {source['id']} review_tier")
        if "evidence_md_row" in source:
            row_num = source["evidence_md_row"]
            if type(row_num) is not int or not 1 <= row_num <= 500:
                raise InputError(f"Source {source['id']} evidence_md_row must be an integer in 1..500")
            if row_num in seen_md_rows:
                raise InputError(f"Duplicate evidence_md_row {row_num} on source {source['id']}")
            seen_md_rows.add(row_num)
        if "failure_wall" in source:
            text(source["failure_wall"], f"source {source['id']} failure_wall")
        url_val = text(source.get("url"), "source url")
        if any(ord(ch) <= 0x20 or ord(ch) == 0x7F or ch in '<>)"\'' for ch in url_val):
            raise InputError(f"Invalid source URL on {source['id']}: contains disallowed characters")
        try:
            parsed = urlsplit(url_val)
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
    living_chasm_support_count = 0

    for source in sources:
        kind = source["kind"]
        kind_counts[kind] = kind_counts.get(kind, 0) + 1
        if kind in MEASURED_SOURCE_KINDS:
            measured_count += 1
        tier = source.get("review_tier", "unspecified")
        tier_counts[tier] = tier_counts.get(tier, 0) + 1
        sp_group = classify_species_group(source["species"])
        species_counts[sp_group] = species_counts.get(sp_group, 0) + 1
        if _is_living_ex_utero_human_support_source(source):
            living_chasm_support_count += 1
        for sid in source["stage_ids"]:
            if sid in stage_counts:
                stage_counts[sid] += 1

    human_transitions = [
        t for t in transitions if classify_species_group(t["species"]) == "Human (Homo sapiens)"
    ]
    ht_demonstrated = sum(1 for t in human_transitions if t["continuity_state"] == "demonstrated")
    ht_contradicted = sum(1 for t in human_transitions if t["continuity_state"] == "contradicted")
    ht_not_reported = sum(1 for t in human_transitions if t["continuity_state"] == "not_reported")
    all_human_unreported = bool(human_transitions) and ht_not_reported == len(human_transitions)
    protected_demonstrated = sum(
        1 for claim in claims
        if claim["id"] in PROTECTED_CLAIMS and claim["status"] not in {"unassessed", "undemonstrated"}
    )
    protected_unestablished = protected_demonstrated == 0

    sources_by_id = {source["id"]: source for source in sources}
    chasm_snapshots: list[str] = []
    goh_src = sources_by_id.get("goh2023")
    if (
        goh_src is not None
        and classify_species_group(goh_src["species"]) == "Human (Homo sapiens)"
        and goh_src["kind"] == "peer_reviewed_human_invivo_observational"
    ):
        chasm_snapshots.append("Cross-sectional human yolk-sac multiomics (Goh 2023, CS15-CS18)")
    machrafi_src = sources_by_id.get("machrafi2026")
    if (
        machrafi_src is not None
        and classify_species_group(machrafi_src["species"]) == "Human (Homo sapiens)"
        and machrafi_src["kind"] == "peer_reviewed_human_invivo_observational"
    ):
        chasm_snapshots.append("In-utero first-trimester umbilical-vein Doppler (Machrafi 2026, 11-14 wk)")

    has_human_sources = "Human (Homo sapiens)" in species_counts
    return {
        "source_count": len(sources),
        "measured_source_count": measured_count,
        "non_measured_source_count": len(sources) - measured_count,
        "source_kind_counts": dict(sorted(kind_counts.items())),
        "review_tier_counts": dict(sorted(tier_counts.items())),
        "species_group_counts": dict(sorted(species_counts.items())),
        "stage_source_counts": stage_counts,
        "human_sources_present": has_human_sources,
        "human_transitions_total": len(human_transitions),
        "human_transitions_demonstrated": ht_demonstrated,
        "human_transitions_contradicted": ht_contradicted,
        "human_transitions_not_reported": ht_not_reported,
        "all_human_transitions_not_reported": all_human_unreported,
        "protected_claims_demonstrated": protected_demonstrated,
        "protected_claims_unestablished": protected_unestablished,
        "human_unbridged_chasm": {
            "applicable_human_sources_present": has_human_sources,
            "from_boundary": "Week 3 (post-Day-14 human in-vitro embryo/interface stop)",
            "to_boundary": "Week 22 (human periviable NICU floor; no ex-utero human support)",
            "living_ex_utero_human_support_sources_in_chasm": living_chasm_support_count,
            "non_support_observational_snapshots_only": chasm_snapshots,
        },
    }


_TRANSITION_STATE_SVG_STYLE = {
    "not_reported": ("#fff5f5", "#c92a2a", "#7a1f1f"),
    "contradicted": ("#fff4e6", "#d9480f", "#8a2c0f"),
    "demonstrated": ("#edf7eb", "#2e6b2e", "#1b4d1b"),
}


def render_atlas_svg(ledger: dict, *, summary: dict | None = None) -> str:
    """Render a deterministic, offline Species x Stage Coverage & Failure-Wall Atlas SVG."""
    stages = ledger["stages"]
    sources = ledger["sources"]
    transitions = ledger["transitions"]
    claims_by_id = {c["id"]: c for c in ledger["claims"]}
    if summary is None:
        summary = _build_atlas_summary(ledger)
    short_labels = {src["id"]: _short_source_label(src) for src in sources}

    # Order species rows: canonical 5 groups present in ledger + any extra custom species sorted.
    all_sources_by_species: dict[str, list[dict]] = {}
    for source in sources:
        all_sources_by_species.setdefault(classify_species_group(source["species"]), []).append(source)
    present_groups = set(all_sources_by_species)
    canonical_present = [g for g in SPECIES_GROUP_ORDER if g in present_groups]
    extra_groups = sorted(
        present_groups - set(SPECIES_GROUP_ORDER),
        key=lambda g: (-len(all_sources_by_species[g]), g),
    )
    all_species_rows = canonical_present + extra_groups
    species_rows = all_species_rows[:MAX_ATLAS_SVG_SPECIES]
    omitted_species_count = len(all_species_rows) - len(species_rows)

    # Bound rendered SVG stage columns so large multi-stage ledgers cannot amplify into huge grids.
    if len(stages) > MAX_ATLAS_SVG_STAGES:
        complete_stages = [st for st in stages if st["id"] == "complete-gestation"]
        other_stages = [st for st in stages if st["id"] != "complete-gestation"]
        displayed_stages = other_stages[: MAX_ATLAS_SVG_STAGES - len(complete_stages)] + complete_stages
    else:
        displayed_stages = list(stages)
    omitted_stages_count = len(stages) - len(displayed_stages)

    # Bound rendered SVG transition strip boxes.
    displayed_transitions = transitions[:MAX_ATLAS_SVG_TRANSITIONS]
    omitted_transitions_count = len(transitions) - len(displayed_transitions)

    # Build (species_group, stage_id) -> list[source] strictly for displayed SVG matrix cells.
    matrix: dict[tuple[str, str], list[dict]] = {
        (sp, st["id"]): [] for sp in species_rows for st in displayed_stages
    }
    sources_by_species: dict[str, list[dict]] = {sp: all_sources_by_species[sp] for sp in species_rows}
    for sp in species_rows:
        for source in sources_by_species[sp]:
            for sid in source["stage_ids"]:
                if (sp, sid) in matrix:
                    matrix[(sp, sid)].append(source)

    # Cap total rendered matrix pills strictly <= MAX_ATLAS_MATRIX_PILLS.
    non_empty_cells = [items for items in matrix.values() if items]
    total_pills_raw = sum(len(items) for items in non_empty_cells)
    if total_pills_raw > MAX_ATLAS_MATRIX_PILLS and non_empty_cells:
        per_cell_pill_cap = max(1, MAX_ATLAS_MATRIX_PILLS // len(non_empty_cells))
    else:
        per_cell_pill_cap = None

    # Layout geometry (pixels)
    margin_x = 24
    species_col_w = 192
    stage_col_w = 186
    wall_col_w = 270
    col_gap = 8
    n_stages = len(displayed_stages)
    total_w = margin_x * 2 + species_col_w + n_stages * (stage_col_w + col_gap) + wall_col_w + col_gap
    inner_w = total_w - 2 * margin_x

    # Pre-wrap header lines so narrow custom ledgers stay cleanly inside viewBox.
    ht_demo = summary["human_transitions_demonstrated"]
    ht_contra = summary["human_transitions_contradicted"]
    ht_total = summary["human_transitions_total"]
    ht_summary = f"{ht_demo}/{ht_total} demonstrated"
    if ht_contra:
        ht_summary += f" ({ht_contra} contradicted)"
    complete_status = (
        "UNDEMONSTRATED"
        if summary["protected_claims_unestablished"]
        else f"{summary['protected_claims_demonstrated']}/{len(PROTECTED_CLAIMS)} demonstrated"
    )
    subtitle_raw = (
        f"Reviewed ledger ({ledger['reviewed_on']}): {summary['source_count']} sources "
        f"({summary['measured_source_count']} peer-reviewed measured, "
        f"{summary['non_measured_source_count']} preliminary/announcement/press/governance/repository) | "
        f"Human transitions: {ht_summary} | Complete human gestation: {complete_status}"
    )
    honesty_raw = (
        "Scientific honesty boundary: species, stages, and source classes are never pooled or concatenated; "
        "no readiness score, clinical setpoint, or biological validation is asserted."
    )
    subtitle_lines = _wrap_text(subtitle_raw, max(52, int((inner_w - 40) / 7.1)), 3)
    honesty_lines = _wrap_text(honesty_raw, max(56, int((inner_w - 40) / 6.5)), 2)
    header_box_h = 46 + len(subtitle_lines) * 18 + len(honesty_lines) * 16 + 10
    header_h = 16 + header_box_h + 10

    # Pre-compute legend wrapping so legend_h always fits all active source-kind chips.
    tier_parts = [f"{tier}: {cnt}" for tier, cnt in sorted(summary["review_tier_counts"].items())]
    legend_hdr_raw = (
        "Source Class Legend (solid border = peer-reviewed measured; "
        "dashed border = non-measured / announcement / preprint / poster / governance / repository; "
        "M = measured, N = non-measured)  •  "
        f"Review tiers: {' | '.join(tier_parts)}"
    )
    legend_hdr_lines = _wrap_text(legend_hdr_raw, max(56, int((inner_w - 28) / 6.6)), 3)
    legend_y = header_h
    active_kinds = [k for k in _SOURCE_KIND_STYLE if k in summary["source_kind_counts"]]
    if not active_kinds:
        active_kinds = list(_SOURCE_KIND_STYLE)[:5]
    chip_start_y = legend_y + 16 + len(legend_hdr_lines) * 15 + 4
    lx = margin_x + 14
    ly = chip_start_y
    chip_layouts: list[tuple[int, int, int, str, str]] = []
    max_chip_bottom = chip_start_y + 18
    for kind in active_kinds:
        _, _, _, label = _SOURCE_KIND_STYLE[kind]
        cnt = summary["source_kind_counts"].get(kind, 0)
        chip_text = f"{label} ({cnt})"
        chip_w = min(inner_w - 28, max(130, len(chip_text) * 6 + 20))
        if lx > margin_x + 14 and lx + chip_w > total_w - margin_x - 12:
            lx = margin_x + 14
            ly += 22
        chip_layouts.append((lx, ly, chip_w, chip_text, kind))
        max_chip_bottom = max(max_chip_bottom, ly + 18)
        lx += chip_w + 8
    legend_box_h = (max_chip_bottom - legend_y) + 10
    legend_h = legend_box_h + 10

    col_header_h = 68

    # Pre-wrap human chasm banner strictly when human row is present.
    chasm_title_lines: list[str] = []
    chasm_note_lines: list[str] = []
    chasm_box_h = 0
    chasm_banner_h = 0
    chasm_living = summary["human_unbridged_chasm"]["living_ex_utero_human_support_sources_in_chasm"]
    if "Human (Homo sapiens)" in species_rows:
        chasm_title_raw = (
            "UNBRIDGED HUMAN CHASM — Week 3 (Day-14 in-vitro stop) → Week 22 (periviable NICU floor): "
            f"{chasm_living} living ex-utero human support studies"
        )
        chasm_snaps = summary["human_unbridged_chasm"]["non_support_observational_snapshots_only"]
        if chasm_snaps:
            chasm_note_raw = (
                "Non-support observational snapshots in this ledger only: "
                + "; ".join(chasm_snaps)
                + "; term ex-vivo perfusions (37–40 wk) are short bench assays."
            )
        else:
            chasm_note_raw = (
                "No living ex-utero human support studies bridge Week 3 through Week 22 in this bounded ledger."
                if chasm_living == 0
                else f"This ledger includes {chasm_living} human clinical cohort source(s) mapped to partial-fetal-support."
            )
        chasm_title_lines = _wrap_text(chasm_title_raw, max(54, int((inner_w - 32) / 6.9)), 2)
        chasm_note_lines = _wrap_text(chasm_note_raw, max(60, int((inner_w - 32) / 6.1)), 2)
        chasm_box_h = 10 + len(chasm_title_lines) * 15 + len(chasm_note_lines) * 14 + 6
        chasm_banner_h = chasm_box_h + 8

    pill_h = 20
    pill_gap = 4
    cell_top_pad = 30
    cell_bottom_pad = 12

    def _displayed_pill_slots(n_items: int) -> int:
        if per_cell_pill_cap is not None and n_items > per_cell_pill_cap:
            return per_cell_pill_cap + 1
        return n_items

    row_heights: dict[str, int] = {}
    for sp in species_rows:
        max_items = max((_displayed_pill_slots(len(matrix[(sp, st["id"])])) for st in displayed_stages), default=0)
        needed = cell_top_pad + max(1, max_items) * (pill_h + pill_gap) + cell_bottom_pad
        row_heights[sp] = max(110, needed)

    matrix_cap_lines: list[str] = []
    matrix_cap_h = 0
    if omitted_species_count > 0 or omitted_stages_count > 0:
        cap_msg = (
            f"Visual matrix bounded to {len(species_rows)}/{len(all_species_rows)} species groups and "
            f"{len(displayed_stages)}/{len(stages)} stages to prevent SVG amplification; "
            "all records remain preserved in sources.csv and evidence_report.json."
        )
        matrix_cap_lines = _wrap_text(cap_msg, max(54, int((inner_w - 28) / 6.5)), 2)
        matrix_cap_h = 12 + len(matrix_cap_lines) * 14 + 10

    # Pre-compute transition strip grid (wraps across rows on narrow canvases so nothing overflows viewBox).
    tr_hdr_raw = (
        f"Same-Unit Stage Continuity Transitions "
        f"(showing {len(displayed_transitions)} of {len(transitions)} edges tracked explicitly — "
        "complete ledger in transitions.csv)"
        if omitted_transitions_count > 0
        else f"Same-Unit Stage Continuity Transitions "
        f"(all {len(transitions)} edges tracked explicitly — never interpolated across studies or species)"
    )
    tr_hdr_lines = _wrap_text(tr_hdr_raw, max(54, int((inner_w - 28) / 6.9)), 2)
    tr_box_h = 52
    tr_row_gap = 8
    tr_box_gap = 10
    tr_boxes_top_offset = 14 + len(tr_hdr_lines) * 15 + 6
    if displayed_transitions:
        avail_tr_w = inner_w - 28
        min_box_w = min(210, avail_tr_w)
        max_cols = max(1, (avail_tr_w + tr_box_gap) // (min_box_w + tr_box_gap))
        tr_cols = min(len(displayed_transitions), max_cols)
        tr_box_w = (avail_tr_w - tr_box_gap * (tr_cols - 1)) // tr_cols
        tr_rows = math.ceil(len(displayed_transitions) / tr_cols)
        trans_strip_h = tr_boxes_top_offset + tr_rows * tr_box_h + (tr_rows - 1) * tr_row_gap + 12
    else:
        tr_cols = 1
        tr_box_w = inner_w - 28
        trans_strip_h = tr_boxes_top_offset + 12

    # Pre-wrap footer lines so narrow canvases stay strictly inside viewBox.
    protected_bits = [
        f"{cid}: {claims_by_id[cid]['status']}"
        for cid in sorted(PROTECTED_CLAIMS)
        if cid in claims_by_id
    ]
    foot_line1_raw = f"Protected Gaps Preserved: {'  •  '.join(protected_bits)}"
    foot_line2_raw = (
        "Generated offline by wombmodels evidence-report (pure Python stdlib, zero network calls). "
        "Bounded ledger only — absence of a record is not proof of absence; biological gates remain unadvanced."
    )
    foot_lines_1 = _wrap_text(foot_line1_raw, max(54, int((inner_w - 28) / 6.7)), 2)
    foot_lines_2 = _wrap_text(foot_line2_raw, max(58, int((inner_w - 28) / 6.1)), 2)
    footer_box_h = 12 + len(foot_lines_1) * 16 + len(foot_lines_2) * 14 + 10
    footer_h = footer_box_h + 22

    row_gap = 10
    grid_top = header_h + legend_h + col_header_h
    grid_body_h = sum(row_heights[sp] + row_gap for sp in species_rows) + chasm_banner_h + matrix_cap_h
    total_h = grid_top + grid_body_h + 18 + trans_strip_h + footer_h

    svg_desc = (
        f"Offline matrix showing {summary['source_count']} reviewed sources across "
        f"{len(all_species_rows)} species groups and {len(stages)} developmental stages, "
        f"{len(transitions)} same-unit stage transitions ({ht_summary} human), "
        f"and {len(PROTECTED_CLAIMS)} protected unestablished claims."
    )

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w} {total_h}" '
            f'width="{total_w}" height="{total_h}" role="img" '
            f'aria-labelledby="atlas-svg-title" aria-describedby="atlas-svg-desc">'
        ),
        '<title id="atlas-svg-title">Species by Stage Coverage and Failure-Wall Atlas</title>',
        f'<desc id="atlas-svg-desc">{escape(svg_desc)}</desc>',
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
        f'<rect x="{margin_x}" y="16" width="{inner_w}" height="{header_box_h}" rx="10" fill="#132238"/>',
        (
            f'<text x="{margin_x + 20}" y="48" font-family="sans-serif" font-size="21" '
            f'font-weight="bold" fill="#ffffff">Species × Stage Coverage &amp; Failure-Wall Atlas</text>'
        ),
    ]
    hy = 70
    for sline in subtitle_lines:
        parts.append(
            f'<text x="{margin_x + 20}" y="{hy}" font-family="sans-serif" font-size="12.5" '
            f'fill="#d7e3f4">{escape(sline)}</text>'
        )
        hy += 18
    for hline in honesty_lines:
        parts.append(
            f'<text x="{margin_x + 20}" y="{hy + 2}" font-family="sans-serif" font-size="11.5" '
            f'fill="#ffcf70">{escape(hline)}</text>'
        )
        hy += 16

    # Legend strip
    parts.append(
        f'<rect x="{margin_x}" y="{legend_y}" width="{inner_w}" '
        f'height="{legend_box_h}" rx="8" fill="#ffffff" stroke="#d5dde8"/>'
    )
    for lidx, lline in enumerate(legend_hdr_lines):
        parts.append(
            f'<text x="{margin_x + 14}" y="{legend_y + 18 + lidx * 15}" font-family="sans-serif" '
            f'font-size="11.5" font-weight="bold" fill="#1f2937">{escape(lline)}</text>'
        )
    for chip_x, chip_y, chip_w, chip_text, kind in chip_layouts:
        fill, stroke, dash, _ = _SOURCE_KIND_STYLE[kind]
        parts.append(
            f'<rect x="{chip_x}" y="{chip_y}" width="{chip_w}" height="18" rx="4" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.3" stroke-dasharray="{dash}"/>'
        )
        parts.append(
            f'<text x="{chip_x + 7}" y="{chip_y + 12.5}" font-family="sans-serif" font-size="10.5" '
            f'fill="#1f2937">{escape(chip_text)}</text>'
        )

    # Column headers
    col_y = header_h + legend_h
    col_rect_h = col_header_h - 6
    parts.append(
        f'<rect x="{margin_x}" y="{col_y}" width="{species_col_w}" height="{col_rect_h}" '
        f'rx="6" fill="#243b53"/>'
    )
    parts.append(
        f'<text x="{margin_x + species_col_w // 2}" y="{col_y + 35}" text-anchor="middle" '
        f'font-family="sans-serif" font-size="12.5" font-weight="bold" fill="#ffffff">Species / Model Group</text>'
    )
    stage_x_map: dict[str, int] = {}
    cur_x = margin_x + species_col_w + col_gap
    for stage in displayed_stages:
        sid = stage["id"]
        stage_x_map[sid] = cur_x
        is_complete = sid == "complete-gestation"
        bg = "#842029" if is_complete else "#243b53"
        parts.append(
            f'<rect x="{cur_x}" y="{col_y}" width="{stage_col_w}" height="{col_rect_h}" '
            f'rx="6" fill="{bg}"/>'
        )
        wrapped = _wrap_text(stage["label"], 22, 3)
        base_y = col_y + (18 if len(wrapped) == 3 else 25 if len(wrapped) == 2 else 35)
        for line_i, line_txt in enumerate(wrapped):
            parts.append(
                f'<text x="{cur_x + stage_col_w // 2}" y="{base_y + line_i * 14}" text-anchor="middle" '
                f'font-family="sans-serif" font-size="11.5" font-weight="bold" fill="#ffffff">{escape(line_txt)}</text>'
            )
        cur_x += stage_col_w + col_gap

    wall_x = cur_x
    parts.append(
        f'<rect x="{wall_x}" y="{col_y}" width="{wall_col_w}" height="{col_rect_h}" '
        f'rx="6" fill="#4a1d1f"/>'
    )
    parts.append(
        f'<text x="{wall_x + wall_col_w // 2}" y="{col_y + 35}" text-anchor="middle" '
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
        sp_bg = "#edf2f7" if is_human else "#ffffff"
        sp_stroke = "#132238" if is_human else "#cbd5e1"
        sp_sw = "1.8" if is_human else "1.1"
        parts.append(
            f'<rect x="{margin_x}" y="{cur_y}" width="{species_col_w}" height="{rh}" rx="6" '
            f'fill="{sp_bg}" stroke="{sp_stroke}" stroke-width="{sp_sw}"/>'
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
        for stage in displayed_stages:
            sid = stage["id"]
            cx = stage_x_map[sid]
            cell_sources = matrix[(sp, sid)]
            is_complete = sid == "complete-gestation"
            if is_complete and not cell_sources:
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

            if is_complete:
                bg_fill, border = "#fff5f5", "#dc3545"
            else:
                bg_fill = "#ffffff" if cell_sources else "#f4f6f9"
                border = "#9fb3c8" if cell_sources else "#dde3ec"
            cell_sw = "1.4" if is_complete else "1"
            parts.append(
                f'<rect x="{cx}" y="{cur_y}" width="{stage_col_w}" height="{rh}" rx="6" '
                f'fill="{bg_fill}" stroke="{border}" stroke-width="{cell_sw}"/>'
            )
            if not cell_sources:
                parts.append(
                    f'<text x="{cx + stage_col_w // 2}" y="{cur_y + rh // 2 + 4}" text-anchor="middle" '
                    f'font-family="sans-serif" font-size="10.5" fill="#486581">No reviewed source</text>'
                )
                continue

            c_meas = sum(1 for s in cell_sources if s["kind"] in MEASURED_SOURCE_KINDS)
            c_non = len(cell_sources) - c_meas
            badge = f"{len(cell_sources)} ({c_meas}M / {c_non}N)"
            if (
                is_human
                and sid == "partial-fetal-support"
                and chasm_living == 0
            ):
                badge = f"{len(cell_sources)} ({c_meas}M/{c_non}N; 0 ex-utero)"
            parts.append(
                f'<text x="{cx + 8}" y="{cur_y + 18}" font-family="sans-serif" font-size="10.5" '
                f'font-weight="bold" fill="#334e68">{escape(badge)}</text>'
            )
            py = cur_y + cell_top_pad
            if per_cell_pill_cap is not None and len(cell_sources) > per_cell_pill_cap:
                rendered_sources = cell_sources[:per_cell_pill_cap]
                omitted_count = len(cell_sources) - per_cell_pill_cap
            else:
                rendered_sources = cell_sources
                omitted_count = 0
            for src in rendered_sources:
                s_fill, s_stroke, s_dash, s_kind_label = _SOURCE_KIND_STYLE[src["kind"]]
                tier = src.get("review_tier", "unspecified")
                short_lbl = short_labels[src["id"]]
                tooltip_raw = (
                    f"{src['title']} | {s_kind_label} | review_tier: {tier} | "
                    f"Interval: {src['interval']} | Boundary: {src['boundary']}"
                )
                tooltip = _truncate_text(tooltip_raw, MAX_ATLAS_TOOLTIP_CHARS)
                src_id_esc = escape(src["id"])
                sid_esc = escape(sid)
                parts.append(f'<g data-source-id="{src_id_esc}" data-stage-id="{sid_esc}">')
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
            if omitted_count > 0:
                parts.append(
                    f'<rect x="{cx + 6}" y="{py}" width="{stage_col_w - 12}" height="{pill_h}" rx="4" '
                    f'fill="#f0f4f8" stroke="#627d98" stroke-width="1" stroke-dasharray="3 2"/>'
                )
                parts.append(
                    f'<text x="{cx + 12}" y="{py + 13.5}" font-family="sans-serif" font-size="9.5" '
                    f'fill="#334e68">+{omitted_count} more (see sources.csv)</text>'
                )

        # Failure-wall column cell (synthesized strictly from ledger sp_sources and live summary)
        wall_text = _summarize_species_failure_walls(sp, sp_sources, summary, short_labels)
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
                f'<rect x="{margin_x}" y="{cur_y}" width="{inner_w}" '
                f'height="{chasm_box_h}" rx="6" fill="url(#chasm-hatch)" '
                f'stroke="#b45309" stroke-width="1.8"/>'
            )
            chy = cur_y + 18
            for ctline in chasm_title_lines:
                parts.append(
                    f'<text x="{margin_x + 16}" y="{chy}" font-family="sans-serif" font-size="12" '
                    f'font-weight="bold" fill="#78350f">{escape(ctline)}</text>'
                )
                chy += 15
            for cnline in chasm_note_lines:
                parts.append(
                    f'<text x="{margin_x + 16}" y="{chy}" font-family="sans-serif" font-size="10.5" '
                    f'fill="#78350f">{escape(cnline)}</text>'
                )
                chy += 14
            cur_y += chasm_banner_h

    if matrix_cap_lines:
        cap_box_h = matrix_cap_h - 6
        parts.append(
            f'<rect x="{margin_x}" y="{cur_y}" width="{inner_w}" height="{cap_box_h}" '
            f'rx="6" fill="#f0f4f8" stroke="#627d98" stroke-width="1"/>'
        )
        for m_i, m_line in enumerate(matrix_cap_lines):
            parts.append(
                f'<text x="{margin_x + 14}" y="{cur_y + 16 + m_i * 14}" font-family="sans-serif" '
                f'font-size="10.5" fill="#334e68">{escape(m_line)}</text>'
            )
        cur_y += matrix_cap_h

    # Stage-transition strip
    trans_y = cur_y + 10
    parts.append(
        f'<rect x="{margin_x}" y="{trans_y}" width="{inner_w}" height="{trans_strip_h}" '
        f'rx="8" fill="#ffffff" stroke="#cbd5e1"/>'
    )
    for tidx, tline in enumerate(tr_hdr_lines):
        parts.append(
            f'<text x="{margin_x + 14}" y="{trans_y + 20 + tidx * 15}" font-family="sans-serif" font-size="12" '
            f'font-weight="bold" fill="#132238">{escape(tline)}</text>'
        )
    if displayed_transitions:
        tr_label_chars = max(18, int((tr_box_w - 16) / 6.0))
        for idx, tr in enumerate(displayed_transitions):
            row_i, col_i = divmod(idx, tr_cols)
            tx = margin_x + 14 + col_i * (tr_box_w + tr_box_gap)
            ty = trans_y + tr_boxes_top_offset + row_i * (tr_box_h + tr_row_gap)
            state = tr["continuity_state"]
            tr_fill, tr_stroke, tr_text_color = _TRANSITION_STATE_SVG_STYLE.get(
                state, ("#fff5f5", "#c92a2a", "#7a1f1f")
            )
            tr_id_disp = tr["id"] if len(tr["id"]) <= tr_label_chars else tr["id"][: tr_label_chars - 1] + "…"
            state_line = f"species: {tr['species']} | state: {state}"
            if len(state_line) > tr_label_chars + 4:
                state_line = state_line[: tr_label_chars + 3] + "…"
            tr_id_esc = escape(tr["id"])
            parts.append(f'<g data-transition-id="{tr_id_esc}" data-continuity-state="{escape(state)}">')
            parts.append(
                f'<rect x="{tx}" y="{ty}" width="{tr_box_w}" height="{tr_box_h}" rx="5" '
                f'fill="{tr_fill}" stroke="{tr_stroke}" stroke-width="1.2"/>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{ty + 16}" font-family="sans-serif" font-size="10.5" '
                f'font-weight="bold" fill="#132238">{escape(tr_id_disp)}</text>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{ty + 31}" font-family="sans-serif" font-size="10" '
                f'fill="{tr_text_color}">{escape(state_line)}</text>'
            )
            parts.append(
                f'<text x="{tx + 8}" y="{ty + 44}" font-family="sans-serif" font-size="9.5" '
                f'fill="#486581">linked units: {len(tr["unit_ids"])} | sources: {len(tr["source_ids"])}</text>'
            )
            parts.append("</g>")

    # Protected claims footer
    foot_y = trans_y + trans_strip_h + 12
    parts.append(
        f'<rect x="{margin_x}" y="{foot_y}" width="{inner_w}" height="{footer_box_h}" '
        f'rx="8" fill="#f1f5f9" stroke="#cbd5e1"/>'
    )
    fy = foot_y + 20
    for fline in foot_lines_1:
        parts.append(
            f'<text x="{margin_x + 14}" y="{fy}" font-family="sans-serif" font-size="11.5" '
            f'font-weight="bold" fill="#132238">{escape(fline)}</text>'
        )
        fy += 16
    for fline in foot_lines_2:
        parts.append(
            f'<text x="{margin_x + 14}" y="{fy + 2}" font-family="sans-serif" font-size="10.5" '
            f'fill="#475569">{escape(fline)}</text>'
        )
        fy += 14
    parts.append("</svg>")
    svg_text = "\n".join(parts) + "\n"
    if len(svg_text.encode("utf-8")) > MAX_ATLAS_OUTPUT_BYTES:
        raise InputError(f"Rendered atlas SVG exceeds {MAX_ATLAS_OUTPUT_BYTES} byte output cap")
    return svg_text


def render_atlas_html(ledger: dict, svg: str, *, summary: dict | None = None) -> str:
    """Render a self-contained offline HTML5 Gestation Coverage & Failure-Wall Atlas (zero external fetches)."""
    if summary is None:
        summary = _build_atlas_summary(ledger)
    stages = ledger["stages"]
    stage_labels = {st["id"]: _truncate_text(st["label"], 120) for st in stages}
    svg_body = svg.split("\n", 1)[1] if svg.startswith("<?xml") else svg
    width_match = re.search(r'\bwidth="(\d+)"', svg_body[:400])
    svg_native_w = int(width_match.group(1)) if width_match else 1820

    short_labels = {src["id"]: _short_source_label(src) for src in ledger["sources"]}
    sources_by_species: dict[str, list[dict]] = {}
    for s in ledger["sources"]:
        sp = classify_species_group(s["species"])
        sources_by_species.setdefault(sp, []).append(s)

    present_groups = set(sources_by_species)
    species_options = [g for g in SPECIES_GROUP_ORDER if g in present_groups] + sorted(
        present_groups - set(SPECIES_GROUP_ORDER)
    )
    species_filter_keys = {
        sp: (sp if len(sp) <= 160 else f"{sp[:120]}…#{sha256(sp.encode('utf-8'))[:8]}")
        for sp in species_options
    }
    kind_options = sorted(summary["source_kind_counts"])
    tier_options = sorted(summary["review_tier_counts"])

    species_summary_rows_html: list[str] = []
    for sp in species_options:
        sp_srcs = sources_by_species[sp]
        sp_meas = sum(1 for s in sp_srcs if s["kind"] in MEASURED_SOURCE_KINDS)
        sp_non = len(sp_srcs) - sp_meas
        covered_stage_ids = {sid for s in sp_srcs for sid in s["stage_ids"]}
        covered_labels_all = [stage_labels[st["id"]] for st in stages if st["id"] in covered_stage_ids]
        covered_disp = covered_labels_all[:24]
        omitted_cov = len(covered_labels_all) - len(covered_disp)
        covered_str = ", ".join(covered_disp) if covered_disp else "None"
        if omitted_cov > 0:
            covered_str += f", +{omitted_cov} more"
        wall_summary = _summarize_species_failure_walls(sp, sp_srcs, summary, short_labels)
        species_summary_rows_html.append(
            "<tr>"
            f"<td><strong>{escape(_truncate_text(sp, 160))}</strong></td>"
            f'<td class="num">{len(sp_srcs)}</td>'
            f"<td>{sp_meas}M / {sp_non}N</td>"
            f"<td>{escape(covered_str)}</td>"
            f"<td>{escape(_truncate_text(wall_summary, MAX_ATLAS_HTML_CELL_CHARS))}</td>"
            "</tr>"
        )

    row_html: list[str] = []
    for idx, src in enumerate(ledger["sources"], 1):
        sp_group = classify_species_group(src["species"])
        sp_key = species_filter_keys[sp_group]
        kind = src["kind"]
        is_measured = kind in MEASURED_SOURCE_KINDS
        fill, stroke, _, kind_label = _SOURCE_KIND_STYLE[kind]
        measured_flag = "measured" if is_measured else "non_measured"
        kind_cls = "kind-pill" if is_measured else "kind-pill non-measured"
        tier = src.get("review_tier", "unspecified")
        md_row = src.get("evidence_md_row", idx)
        stage_ids_str = ",".join(src["stage_ids"])
        display_stage_ids = src["stage_ids"][:24]
        omitted_stages = len(src["stage_ids"]) - len(display_stage_ids)
        stage_badges = " ".join(
            f'<span class="stage-tag">{escape(stage_labels.get(sid, sid))}</span>'
            for sid in display_stage_ids
        )
        if omitted_stages > 0:
            stage_badges += f' <span class="stage-tag">+{omitted_stages} more</span>'
        display_ref = _truncate_text(_display_url_without_scheme(src["url"]), MAX_ATLAS_HTML_CELL_CHARS)
        wall_note = src.get("failure_wall", "")
        wall_block = (
            f'<div class="wall-callout"><strong>Failure / attrition wall:</strong> '
            f'{escape(_truncate_text(wall_note, MAX_ATLAS_HTML_CELL_CHARS))}</div>'
            if wall_note
            else ""
        )
        row_html.append(
            f'<tr data-species="{escape(sp_key)}" data-kind="{escape(kind)}" '
            f'data-tier="{escape(tier)}" data-stages="{escape(stage_ids_str)}" '
            f'data-measured="{measured_flag}">'
            f'<td class="num">{md_row}</td>'
            f'<td><strong>{escape(_truncate_text(src["title"], MAX_ATLAS_HTML_CELL_CHARS))}</strong>'
            f'<div class="meta-id"><code>{escape(src["id"])}</code> · <code class="ref">{escape(display_ref)}</code></div></td>'
            f'<td><div>{escape(_truncate_text(sp_group, 160))}</div><div class="sub">{escape(_truncate_text(src["species"], 240))}</div></td>'
            f'<td>{stage_badges}</td>'
            f'<td><span class="{kind_cls}" style="background:{fill};border-color:{stroke}">{escape(kind_label)}</span>'
            f'<div class="tier-pill">{escape(tier)}</div></td>'
            f'<td>{escape(_truncate_text(src["interval"], MAX_ATLAS_HTML_CELL_CHARS))}</td>'
            f'<td>{wall_block}<div>{escape(_truncate_text(src["boundary"], MAX_ATLAS_HTML_CELL_CHARS))}</div></td>'
            "</tr>"
        )

    _state_badge_cls = {
        "not_reported": "gap-badge",
        "contradicted": "warn-badge",
        "demonstrated": "ok-badge",
    }
    transition_rows_html = []
    for tr in ledger["transitions"]:
        b_cls = _state_badge_cls.get(tr["continuity_state"], "gap-badge")
        transition_rows_html.append(
            "<tr>"
            f'<td><code>{escape(tr["id"])}</code></td>'
            f'<td>{escape(stage_labels.get(tr["from_stage_id"], tr["from_stage_id"]))} → '
            f'{escape(stage_labels.get(tr["to_stage_id"], tr["to_stage_id"]))}</td>'
            f'<td>{escape(_truncate_text(tr["species"], 160))}</td>'
            f'<td><span class="{b_cls}">{escape(tr["continuity_state"])}</span></td>'
            f'<td>{len(tr["unit_ids"])}</td>'
            f'<td>{escape(_truncate_text(tr["boundary"], MAX_ATLAS_HTML_CELL_CHARS))}</td>'
            "</tr>"
        )

    protected_rows_html = []
    for claim in ledger["claims"]:
        if claim["id"] in PROTECTED_CLAIMS:
            protected_rows_html.append(
                "<tr>"
                f'<td><code>{escape(claim["id"])}</code></td>'
                f'<td><span class="gap-badge">{escape(claim["status"])}</span></td>'
                f'<td>{escape(_truncate_text(claim["text"], MAX_ATLAS_HTML_CELL_CHARS))}</td>'
                f'<td>{escape(_truncate_text(claim["boundary"], MAX_ATLAS_HTML_CELL_CHARS))}</td>'
                "</tr>"
            )

    species_opts_html = "".join(
        f'<option value="{escape(species_filter_keys[sp])}">{escape(_truncate_text(sp, 160))}</option>'
        for sp in species_options
    )
    stage_opts_html = "".join(
        f'<option value="{escape(st["id"])}">{escape(stage_labels[st["id"]])}</option>'
        for st in stages
    )
    kind_opts_html = "".join(
        f'<option value="{escape(k)}">{escape(_SOURCE_KIND_STYLE[k][3])} ({summary["source_kind_counts"][k]})</option>'
        for k in kind_options
    )
    tier_opts_html = "".join(
        f'<option value="{escape(t)}">{escape(t)} ({summary["review_tier_counts"][t]})</option>'
        for t in tier_options
    )

    tier_summary = "; ".join(f"{k}: {v}" for k, v in sorted(summary["review_tier_counts"].items()))
    ext_reviewed_count = summary["review_tier_counts"].get("external_peer_reviewed", 0)
    pending_count = summary["review_tier_counts"].get("owner_reviewed_external_pending", 0)
    if ext_reviewed_count == 0 and pending_count == summary["source_count"]:
        tier_kpi_val = f"{pending_count} pending"
    else:
        tier_kpi_val = f"{ext_reviewed_count} / {summary['source_count']} external"

    ht_demo = summary["human_transitions_demonstrated"]
    ht_contra = summary["human_transitions_contradicted"]
    ht_not_rep = summary["human_transitions_not_reported"]
    ht_total = summary["human_transitions_total"]
    if summary["all_human_transitions_not_reported"]:
        ht_lbl = "Demonstrated human stage transitions (all not_reported)"
    else:
        ht_lbl = (
            f"Demonstrated human stage transitions "
            f"({ht_contra} contradicted, {ht_not_rep} not_reported)"
        )
    prot_demo = summary["protected_claims_demonstrated"]
    prot_total = len(PROTECTED_CLAIMS)

    chasm_kpi_html = ""
    if "Human (Homo sapiens)" in species_options:
        chasm_living = summary["human_unbridged_chasm"]["living_ex_utero_human_support_sources_in_chasm"]
        chasm_kpi_html = (
            '<div class="kpi chasm"><div class="val">Week 3 → Week 22</div>'
            f'<div class="lbl">Unbridged Human Chasm ({chasm_living} living ex-utero human support studies)</div></div>\n'
        )

    html_doc = (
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
        ".kpi{background:#fff;border:1px solid #d5dde8;border-radius:8px;padding:12px 14px;min-width:0;overflow-wrap:anywhere}"
        ".kpi .val{font-size:1.35rem;font-weight:700;color:#132238;min-width:0;overflow-wrap:anywhere}"
        ".kpi .lbl{font-size:.82rem;color:#486581;margin-top:2px;overflow-wrap:anywhere}"
        ".kpi.alert{background:#fff5f5;border-color:#f5c2c7}.kpi.alert .val{color:#842029}"
        ".kpi.chasm{background:#fff8e6;border-color:#f0ad4e}.kpi.chasm .val{color:#78350f}"
        ".svg-card{background:#fff;border:1px solid #d5dde8;border-radius:10px;padding:12px;margin-bottom:18px;overflow-x:auto}"
        f".svg-card svg{{display:block;width:{svg_native_w}px;max-width:none;height:auto}}"
        ".panel{background:#fff;border:1px solid #d5dde8;border-radius:10px;padding:16px;margin-bottom:18px}"
        ".panel h2{margin:0 0 10px 0;font-size:1.15rem;color:#132238}"
        ".filters{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-bottom:12px}"
        ".filters select,.filters input{padding:6px 10px;border:1px solid #627d98;border-radius:6px;font-size:.88rem;background:#fff;color:#102a43}"
        "#f-search{flex:1 1 260px;max-width:100%;min-width:0}"
        ".filters button{padding:6px 12px;border:1px solid #334e68;border-radius:6px;background:#243b53;color:#fff;cursor:pointer;font-size:.86rem}"
        ".filters button:focus-visible,.filters select:focus-visible,.filters input:focus-visible,.scroll-region:focus-visible{outline:2px solid #1f5fa8;outline-offset:2px}"
        ".count-note{font-size:.88rem;color:#334e68;font-weight:600;margin-left:auto}"
        ".noscript-note{background:#fff8e6;border:1px solid #f0ad4e;border-radius:6px;padding:8px 12px;font-size:.86rem;color:#78350f;margin-bottom:12px}"
        ".table-wrap{overflow-x:auto}"
        ".table-wrap.sources-scroll{max-height:75vh;overflow:auto}"
        "table{width:100%;border-collapse:separate;border-spacing:0;font-size:.84rem}"
        "th,td{border-right:1px solid #dce3ec;border-bottom:1px solid #dce3ec;padding:8px 9px;vertical-align:top;text-align:left}"
        "th:first-child,td:first-child{border-left:1px solid #dce3ec}"
        "thead tr:first-child th{border-top:1px solid #dce3ec}"
        "th{background:#f0f4f8;color:#102a43;font-weight:700;position:sticky;top:0;z-index:1}"
        "td.num{text-align:right;font-variant-numeric:tabular-nums;color:#486581;width:36px}"
        ".empty-row td{text-align:center;color:#486581;font-style:italic;padding:16px}"
        ".meta-id{margin-top:4px;font-size:.76rem;color:#486581;word-break:break-all}"
        ".sub{font-size:.78rem;color:#486581;margin-top:3px}"
        ".stage-tag{display:inline-block;background:#eef2f7;border:1px solid #cbd5e1;border-radius:4px;padding:2px 6px;margin:1px 2px;font-size:.75rem}"
        ".kind-pill{display:inline-block;border:1.5px solid #486581;border-radius:4px;padding:2px 7px;font-size:.76rem;font-weight:600}"
        ".kind-pill.non-measured{border-style:dashed}"
        ".tier-pill{margin-top:4px;font-size:.74rem;color:#486581;font-family:monospace}"
        ".wall-callout{background:#fff5f2;border-left:3px solid #c92a2a;padding:4px 7px;margin-bottom:5px;font-size:.8rem;color:#5c2018}"
        ".gap-badge{display:inline-block;background:#fff5f5;border:1px solid #dc3545;color:#842029;border-radius:4px;padding:2px 7px;font-weight:700;font-size:.78rem}"
        ".warn-badge{display:inline-block;background:#fff4e6;border:1px solid #d9480f;color:#8a2c0f;border-radius:4px;padding:2px 7px;font-weight:700;font-size:.78rem}"
        ".ok-badge{display:inline-block;background:#edf7eb;border:1px solid #2e6b2e;color:#1b4d1b;border-radius:4px;padding:2px 7px;font-weight:700;font-size:.78rem}"
        "code{background:#f0f4f8;padding:1px 4px;border-radius:3px;font-size:.78rem}"
        ".footer{font-size:.82rem;color:#486581;margin-top:8px}"
        "@media (max-width:650px){body{padding:12px}.kpis{grid-template-columns:1fr}.filters{flex-direction:column;align-items:stretch}#f-search{flex:0 0 auto;width:100%}.count-note{margin-left:0}}"
        "</style>\n"
        "</head>\n"
        "<body>\n"
        '<div class="wrap">\n'
        '<header class="hero">\n'
        "<h1>Gestation Coverage &amp; Failure-Wall Atlas</h1>\n"
        f'<p>Reviewed ledger date: <strong>{escape(ledger["reviewed_on"])}</strong> · '
        f'Scope: {escape(ledger["scope"])}</p>\n'
        '<p class="warn">Offline pure-stdlib artifact (zero external network fetches). '
        'Species, developmental intervals, and source classes remain strictly separated; '
        'no readiness score, clinical setpoint, or complete human gestation capability is asserted.</p>\n'
        "</header>\n"
        "<main>\n"
        '<div class="kpis">\n'
        f'<div class="kpi"><div class="val">{summary["source_count"]}</div><div class="lbl">Reviewed ledger sources</div></div>\n'
        f'<div class="kpi"><div class="val">{summary["measured_source_count"]} / {summary["non_measured_source_count"]}</div>'
        '<div class="lbl">Peer-reviewed measured vs non-measured / announcement / governance</div></div>\n'
        f'<div class="kpi"><div class="val">{escape(tier_kpi_val)}</div>'
        f'<div class="lbl">Review-tier distribution ({escape(tier_summary)})</div></div>\n'
        f"{chasm_kpi_html}"
        f'<div class="kpi alert"><div class="val">{ht_demo} / {ht_total}</div>'
        f'<div class="lbl">{escape(ht_lbl)}</div></div>\n'
        f'<div class="kpi alert"><div class="val">{prot_demo} / {prot_total}</div>'
        '<div class="lbl">Protected claims demonstrated (gestation / surrogacy / defects)</div></div>\n'
        "</div>\n"
        '<div class="svg-card scroll-region" tabindex="0" role="region" '
        'aria-label="Scrollable Species by Stage Coverage Atlas">\n'
        f"{svg_body}"
        "</div>\n"
        '<section class="panel">\n'
        '<h2 id="species-summary-heading">Species Coverage &amp; Failure-Wall Summary</h2>\n'
        '<div class="table-wrap scroll-region" tabindex="0" role="region" aria-labelledby="species-summary-heading">\n'
        '<table id="species-summary-table" aria-labelledby="species-summary-heading">\n'
        '<thead><tr><th scope="col">Species / Model Group</th><th scope="col">Sources</th>'
        '<th scope="col">Measured / Non-Measured</th><th scope="col">Stages Covered</th>'
        '<th scope="col">Key Attrition &amp; Failure Walls</th></tr></thead>\n'
        "<tbody>\n"
        + "\n".join(species_summary_rows_html)
        + "\n</tbody>\n</table>\n</div>\n</section>\n"
        '<section class="panel">\n'
        '<h2 id="sources-heading">Reviewed Sources, Stage Coverage &amp; Failure Boundaries</h2>\n'
        '<noscript><p class="noscript-note">Interactive filtering requires JavaScript; '
        'all sources, transitions, and failure boundaries remain visible below.</p></noscript>\n'
        '<div class="filters">\n'
        '<select id="f-species" aria-label="Filter by species"><option value="">All species groups</option>'
        f"{species_opts_html}</select>\n"
        '<select id="f-stage" aria-label="Filter by stage"><option value="">All developmental stages</option>'
        f"{stage_opts_html}</select>\n"
        '<select id="f-kind" aria-label="Filter by source class"><option value="">All source classes</option>'
        f"{kind_opts_html}</select>\n"
        '<select id="f-measured" aria-label="Filter by evidence class"><option value="">All evidence classes</option>'
        f'<option value="measured">Peer-reviewed measured ({summary["measured_source_count"]})</option>'
        f'<option value="non_measured">Non-measured / announcement / governance ({summary["non_measured_source_count"]})</option>'
        "</select>\n"
        '<select id="f-tier" aria-label="Filter by review tier"><option value="">All review tiers</option>'
        f"{tier_opts_html}</select>\n"
        '<input id="f-search" type="search" aria-label="Search sources" placeholder="Search title, ID, interval, boundary…">\n'
        '<button type="button" id="f-reset">Reset</button>\n'
        f'<span class="count-note" id="f-count" role="status" aria-live="polite">Showing {summary["source_count"]} of {summary["source_count"]} sources</span>\n'
        "</div>\n"
        '<div class="table-wrap sources-scroll scroll-region" tabindex="0" role="region" aria-labelledby="sources-heading">\n'
        '<table id="sources-table" aria-labelledby="sources-heading">\n'
        '<thead><tr><th scope="col">#</th><th scope="col">Source &amp; Reference</th><th scope="col">Species / Model</th>'
        '<th scope="col">Stages Covered</th><th scope="col">Source Class &amp; Review Tier</th>'
        '<th scope="col">Reported Interval</th><th scope="col">Failure / Attrition Boundary</th></tr></thead>\n'
        "<tbody>\n"
        + "\n".join(row_html)
        + '\n<tr id="f-empty" class="empty-row" hidden><td colspan="7">No sources match the active filters. Use Reset to restore all sources.</td></tr>'
        + "\n</tbody>\n</table>\n</div>\n</section>\n"
        '<section class="panel">\n'
        '<h2 id="transitions-heading">Stage Transitions (Same-Unit Continuity Ledger)</h2>\n'
        '<div class="table-wrap scroll-region" tabindex="0" role="region" aria-labelledby="transitions-heading">\n'
        '<table id="transitions-table" aria-labelledby="transitions-heading">'
        '<thead><tr><th scope="col">Transition ID</th><th scope="col">Edge</th><th scope="col">Species</th>'
        '<th scope="col">Continuity State</th><th scope="col">Linked Units</th><th scope="col">Boundary</th></tr></thead><tbody>\n'
        + "\n".join(transition_rows_html)
        + "\n</tbody></table>\n</div>\n</section>\n"
        '<section class="panel">\n'
        '<h2 id="protected-heading">Protected Claims (Unassessed / Undemonstrated Gaps)</h2>\n'
        '<div class="table-wrap scroll-region" tabindex="0" role="region" aria-labelledby="protected-heading">\n'
        '<table id="protected-table" aria-labelledby="protected-heading">'
        '<thead><tr><th scope="col">Claim ID</th><th scope="col">Status</th><th scope="col">Statement</th><th scope="col">Boundary</th></tr></thead><tbody>\n'
        + "\n".join(protected_rows_html)
        + "\n</tbody></table>\n</div>\n</section>\n"
        "</main>\n"
        '<footer class="footer">Generated offline by <code>wombmodels evidence-report</code>. '
        'Full clickable URLs remain in <code>sources.csv</code>, <code>evidence_report.json</code>, and <code>REPORT.md</code>; '
        'this standalone HTML enforces a strict zero-network Content-Security-Policy.</footer>\n'
        "</div>\n"
        "<script>\n"
        "(function(){\n"
        "  var sp=document.getElementById('f-species'), st=document.getElementById('f-stage'),\n"
        "      kd=document.getElementById('f-kind'), ms=document.getElementById('f-measured'),\n"
        "      tr=document.getElementById('f-tier'), q=document.getElementById('f-search'),\n"
        "      rst=document.getElementById('f-reset'), cnt=document.getElementById('f-count'),\n"
        "      emptyRow=document.getElementById('f-empty'),\n"
        "      rows=Array.prototype.slice.call(document.querySelectorAll('#sources-table tbody tr[data-species]'));\n"
        "  function apply(){\n"
        "    var sv=sp.value, stv=st.value, kv=kd.value, mv=ms.value, tv=tr.value,\n"
        "        qv=q.value.trim().toLowerCase(), shown=0;\n"
        "    rows.forEach(function(r){\n"
        "      var ok=(!sv || r.getAttribute('data-species')===sv)\n"
        "        && (!stv || r.getAttribute('data-stages').split(',').indexOf(stv)!==-1)\n"
        "        && (!kv || r.getAttribute('data-kind')===kv)\n"
        "        && (!mv || r.getAttribute('data-measured')===mv)\n"
        "        && (!tv || r.getAttribute('data-tier')===tv)\n"
        "        && (!qv || r.textContent.toLowerCase().indexOf(qv)!==-1);\n"
        "      r.style.display=ok ? '' : 'none';\n"
        "      if(ok){shown++;}\n"
        "    });\n"
        "    if(emptyRow){emptyRow.hidden=shown>0;}\n"
        "    cnt.textContent='Showing '+shown+' of '+rows.length+' sources';\n"
        "  }\n"
        "  [sp,st,kd,ms,tr].forEach(function(el){el.addEventListener('change',apply);});\n"
        "  q.addEventListener('input',apply);\n"
        "  rst.addEventListener('click',function(){sp.value='';st.value='';kd.value='';ms.value='';tr.value='';q.value='';apply();});\n"
        "})();\n"
        "</script>\n"
        "</body>\n"
        "</html>\n"
    )
    if len(html_doc.encode("utf-8")) > MAX_ATLAS_OUTPUT_BYTES:
        raise InputError(f"Rendered atlas HTML exceeds {MAX_ATLAS_OUTPUT_BYTES} byte output cap")
    return html_doc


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
    atlas_svg = render_atlas_svg(ledger, summary=atlas_summary)
    atlas_html = render_atlas_html(ledger, atlas_svg, summary=atlas_summary)
    tier_md = "; ".join(f"`{k}`: {v}" for k, v in sorted(atlas_summary["review_tier_counts"].items()))
    species_md = "; ".join(f"{k}: {v}" for k, v in sorted(atlas_summary["species_group_counts"].items()))
    lines = ["# Artificial gestation evidence map", "", f"Reviewed: {ledger['reviewed_on']}.", "",
             ledger["scope"], "", "Complete human gestation, surrogacy replacement and fewer congenital defects remain undemonstrated in this ledger.",
             "No biological assay was performed. This is a bounded reviewed-source ledger, not a systematic review.", "",
             "## Atlas & source summary", "",
             f"- Sources indexed: `{atlas_summary['source_count']}` (`{atlas_summary['measured_source_count']}` peer-reviewed measured, `{atlas_summary['non_measured_source_count']}` non-measured/preliminary/announcement/governance/repository).",
             f"- Review tiers: {tier_md}.",
             f"- Species groups: {species_md}."]
    if atlas_summary["human_sources_present"]:
        chasm_living = atlas_summary["human_unbridged_chasm"]["living_ex_utero_human_support_sources_in_chasm"]
        lines.append(
            f"- Unbridged human chasm: Week 3 (post-Day-14 in-vitro stop) -> Week 22 (periviable NICU floor) "
            f"with `{chasm_living}` living ex-utero human support studies."
        )
    lines.extend([
        "- Offline visual atlas outputs: `gestation_atlas.svg`, `gestation_atlas.html`, `sources.csv` (zero external network fetches).",
        "",
    ])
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
