import copy
import csv
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from wombmodels.artifacts import InputError, read_json
from wombmodels.bundle_verification import verify_bundle
from wombmodels.evidence import (
    MEASURED_SOURCE_KINDS,
    PROTECTED_CLAIMS,
    REVIEW_TIERS,
    SOURCE_KIND_EXPECTED_STATUS,
    SOURCE_KINDS,
    _build_atlas_summary,
    classify_species_group,
    evidence_report,
    render_atlas_html,
    render_atlas_svg,
    validate_ledger,
)

ROOT = Path(__file__).resolve().parents[1]


def ledger():
    return json.loads((ROOT / "config/evidence.json").read_text(encoding="utf-8"))


def by_id(items, item_id):
    return next(item for item in items if item["id"] == item_id)


class EvidenceTests(unittest.TestCase):
    def test_species_intervals_statuses_and_stages_preserved_in_report(self):
        original = ledger()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            evidence_report(ROOT / "config/evidence.json", output)
            report = json.loads((output / "evidence_report.json").read_text(encoding="utf-8"))
            for key in ("claims", "sources", "stages", "requirements", "transitions"):
                self.assertEqual(report[key], original[key])
            self.assertFalse(report["complete_human_gestation_demonstrated"])
            stage_map = (output / "stage_map.csv").read_text(encoding="utf-8")
            self.assertIn("mouse postimplantation embryo", stage_map)
            self.assertIn("ovine fetal lamb", stage_map)
            self.assertIn("human", stage_map)
            self.assertNotIn("readiness", stage_map)
            transitions_csv = (output / "transitions.csv").read_text(encoding="utf-8")
            self.assertIn("preimplantation-to-interface", transitions_csv)
            self.assertIn("not_reported", transitions_csv)
            self.assertIn("unit_ids", transitions_csv)
            self.assertNotIn("readiness", transitions_csv)
            with (output / "claims.csv").open(encoding="utf-8", newline="") as handle:
                claims_csv = list(csv.DictReader(handle))
            lamb_claim = next(row for row in claims_csv if row["claim_id"] == "lamb-partial-support")
            self.assertEqual(json.loads(lamb_claim["interval_components"])[0]["maximum"], 28)
            with (output / "sources.csv").open(encoding="utf-8", newline="") as handle:
                sources_csv = list(csv.DictReader(handle))
            self.assertEqual(len(sources_csv), 54)
            self.assertEqual({row["source_id"] for row in sources_csv}, {s["id"] for s in original["sources"]})

    def test_report_bundle_verifies_strictly_and_records_its_rerun_command(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report"
            evidence_report(ROOT / "config/evidence.json", output)
            checked = verify_bundle(output, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertEqual(checked["errors"], [])
            self.assertEqual(checked["warnings"], [])
            self.assertIn("evidence-report", checked["rerun_command"])

    def test_54_source_ledger_matches_evidence_md_rows_and_honesty_invariants(self):
        data = ledger()
        validate_ledger(data)
        self.assertEqual(data["review_tier"], "owner_reviewed_external_pending")

        ev_md_lines = (ROOT / "EVIDENCE.md").read_text(encoding="utf-8").splitlines()
        table_rows = ev_md_lines[6:60]
        self.assertEqual(len(table_rows), 54)

        sources = data["sources"]
        self.assertEqual(len(sources), 54)
        self.assertEqual([s["evidence_md_row"] for s in sources], list(range(1, 55)))
        for source, md_row in zip(sources, table_rows):
            with self.subTest(row=source["evidence_md_row"], source_id=source["id"]):
                self.assertIn(source["url"], md_row)
                self.assertEqual(source["review_tier"], "owner_reviewed_external_pending")
                self.assertNotIn("complete-gestation", source["stage_ids"])
                self.assertIn(source["kind"], SOURCE_KINDS)

        # Species coverage spans all 5 canonical groups and sums to 54.
        groups: dict[str, int] = {}
        for source in sources:
            grp = classify_species_group(source["species"])
            groups[grp] = groups.get(grp, 0) + 1
        self.assertEqual(sum(groups.values()), 54)
        for expected_group in (
            "Human (Homo sapiens)",
            "Cynomolgus monkey (Macaca fascicularis)",
            "Mouse (Mus musculus)",
            "Sheep (Ovis aries)",
            "Pig (Sus scrofa)",
        ):
            self.assertGreater(groups.get(expected_group, 0), 0, expected_group)

        # Key scientific classification & non-pooling invariants on the 54-source ledger.
        self.assertEqual(by_id(sources, "goh2023")["kind"], "peer_reviewed_human_exvivo")
        self.assertEqual(by_id(sources, "gong2023")["interval_components"][0]["minimum"], 6)
        self.assertEqual(by_id(sources, "zhai2023")["interval_components"][0]["minimum"], 7)
        self.assertEqual(by_id(data["claims"], "cynomolgus-day25-wall")["source_ids"], ["gong2023"])
        self.assertNotIn("long-term-outcomes", by_id(sources, "baldauf2026")["stage_ids"])
        self.assertNotIn("implantation-interface", by_id(sources, "cynomolgus_embryoid2026")["stage_ids"])
        self.assertEqual(
            by_id(sources, "naseh2026")["interval_components"],
            [{"axis": "gestational_age", "unit": "dGA", "minimum": 154, "maximum": 167}],
        )
        self.assertEqual(
            by_id(sources, "heyer2026")["interval_components"][0],
            {"axis": "gestational_age", "unit": "dGA", "minimum": 259, "maximum": 276},
        )
        self.assertEqual(
            by_id(sources, "loza2026")["interval_components"][0],
            {"axis": "gestational_age", "unit": "dGA", "minimum": 259, "maximum": 278},
        )
        self.assertNotIn("interval_components", by_id(sources, "wu2026"))

        # All 5/5 human transitions remain not_reported with empty linkage.
        human_transitions = [t for t in data["transitions"] if t["species"] == "human"]
        self.assertEqual(len(human_transitions), 5)
        for tr in human_transitions:
            self.assertEqual(tr["continuity_state"], "not_reported")
            self.assertEqual(tr["unit_ids"], [])
            self.assertEqual(tr["source_ids"], [])
            self.assertEqual(tr["claim_ids"], [])

        # All 3/3 protected claims remain undemonstrated / unassessed.
        for claim_id in PROTECTED_CLAIMS:
            claim = by_id(data["claims"], claim_id)
            self.assertIn(claim["status"], {"undemonstrated", "unassessed"})
            self.assertEqual(claim["species"], "human")
            self.assertEqual(claim["source_ids"], [])

    def test_expanded_source_kinds_enforce_strict_claim_and_transition_separation(self):
        # Every measured source kind can support a source_reported claim.
        for kind in sorted(MEASURED_SOURCE_KINDS):
            with self.subTest(measured_kind=kind):
                data = ledger()
                src = copy.deepcopy(by_id(data["sources"], "partridge2017"))
                src["id"] = f"test_{kind}"
                src["kind"] = kind
                src["species"] = f"test species for {kind}"
                src["stage_ids"] = ["partial-fetal-support"]
                src.pop("interval_components", None)
                src.pop("evidence_md_row", None)
                data["sources"].append(src)
                data["claims"].append({
                    "id": f"claim_{kind}",
                    "text": "Bounded measured observation summary.",
                    "status": "source_reported",
                    "species": src["species"],
                    "interval": src["interval"],
                    "stage_ids": ["partial-fetal-support"],
                    "source_ids": [src["id"]],
                    "boundary": "Bounded single-source test fixture.",
                })
                validate_ledger(data)

        # Every non-measured source kind must NEVER satisfy source_reported or establish transition continuity.
        non_measured = sorted(SOURCE_KINDS - MEASURED_SOURCE_KINDS)
        self.assertEqual(len(non_measured), 8)
        for kind in non_measured:
            with self.subTest(non_measured_kind=kind):
                data = ledger()
                src = {
                    "id": f"nonmeas_{kind}",
                    "title": f"Non-measured fixture ({kind})",
                    "url": "https://example.org/non-measured-fixture",
                    "kind": kind,
                    "review_tier": "owner_reviewed_external_pending",
                    "species": "ovine test model",
                    "interval": "Non-measured test interval",
                    "stage_ids": ["partial-fetal-support", "birth-transition"],
                    "boundary": "Non-measured source class fixture.",
                }
                data["sources"].append(src)
                expected_status = SOURCE_KIND_EXPECTED_STATUS[kind]
                self.assertIn(expected_status, {"announced", "discussion_scope"})

                # Valid when claim keeps the expected non-measured status.
                claim = {
                    "id": f"claim_nonmeas_{kind}",
                    "text": "Non-measured claim preserving source class.",
                    "status": expected_status,
                    "species": src["species"],
                    "interval": src["interval"],
                    "unit_ids": ["unit-1"],
                    "stage_ids": ["partial-fetal-support", "birth-transition"],
                    "source_ids": [src["id"]],
                    "boundary": "Preserves non-measured source class.",
                }
                data["claims"].append(claim)
                validate_ledger(data)

                # Rejected if upgraded to source_reported.
                upgraded = copy.deepcopy(data)
                by_id(upgraded["claims"], claim["id"])["status"] = "source_reported"
                with self.assertRaisesRegex(InputError, "upgrades its source class"):
                    validate_ledger(upgraded)

                # Rejected if cited to establish transition continuity.
                trans_bad = copy.deepcopy(data)
                tr = by_id(trans_bad["transitions"], "fetal-support-to-neonatal-transition")
                tr.update({
                    "species": src["species"],
                    "continuity_state": "demonstrated",
                    "unit_ids": ["unit-1"],
                    "source_ids": [src["id"]],
                    "claim_ids": [claim["id"]],
                    "source_locations": [{"source_id": src["id"], "locator": "test locator"}],
                })
                with self.assertRaisesRegex(InputError, "cannot establish transition continuity"):
                    validate_ledger(trans_bad)

    def test_review_tier_and_optional_source_metadata_validation(self):
        # Both valid review tiers accepted; omitting optional review_tier remains accepted.
        for tier in sorted(REVIEW_TIERS):
            with self.subTest(valid_tier=tier):
                data = ledger()
                data["review_tier"] = tier
                by_id(data["sources"], "partridge2017")["review_tier"] = tier
                validate_ledger(data)

        data = ledger()
        data.pop("review_tier", None)
        by_id(data["sources"], "partridge2017").pop("review_tier", None)
        validate_ledger(data)

        # Invalid review_tier values rejected on ledger and on sources.
        for bad_tier in ("peer_reviewed", "approved", "", None, True, [], 123):
            with self.subTest(bad_ledger_tier=bad_tier):
                data = ledger()
                data["review_tier"] = bad_tier
                with self.assertRaisesRegex(InputError, "review_tier"):
                    validate_ledger(data)
            with self.subTest(bad_source_tier=bad_tier):
                data = ledger()
                by_id(data["sources"], "partridge2017")["review_tier"] = bad_tier
                with self.assertRaisesRegex(InputError, "review_tier"):
                    validate_ledger(data)

        # Invalid evidence_md_row, duplicate evidence_md_row, and empty failure_wall rejected.
        for bad_row in (0, -1, True, "1", 501, 1.5):
            with self.subTest(bad_row=bad_row):
                data = ledger()
                by_id(data["sources"], "partridge2017")["evidence_md_row"] = bad_row
                with self.assertRaisesRegex(InputError, "evidence_md_row"):
                    validate_ledger(data)
        data = ledger()
        by_id(data["sources"], "church2018")["evidence_md_row"] = by_id(data["sources"], "partridge2017")["evidence_md_row"]
        with self.assertRaisesRegex(InputError, "Duplicate evidence_md_row"):
            validate_ledger(data)
        data = ledger()
        by_id(data["sources"], "partridge2017")["failure_wall"] = "   "
        with self.assertRaisesRegex(InputError, "failure_wall"):
            validate_ledger(data)

    def test_claim_intervals_cannot_exceed_or_relabel_source_axes(self):
        data = ledger()
        validate_ledger(data)

        data = ledger()
        by_id(data["claims"], "lamb-partial-support")["interval_components"][0]["maximum"] = 29
        with self.assertRaisesRegex(InputError, "extends or changes source"):
            validate_ledger(data)

        data = ledger()
        by_id(data["claims"], "mouse-embryonic-interval")["interval_components"][0]["unit"] = "day"
        with self.assertRaisesRegex(InputError, "extends or changes source"):
            validate_ledger(data)

        data = ledger()
        by_id(data["claims"], "lamb-partial-support").pop("interval_components")
        with self.assertRaisesRegex(InputError, "omits structured intervals"):
            validate_ledger(data)

    def test_malformed_structured_interval_components_are_rejected(self):
        malformed = (
            {"axis": "support_duration", "unit": "day", "minimum": True, "maximum": 28},
            {"axis": "support_duration", "unit": "day", "minimum": 0, "maximum": float("nan")},
            {"axis": "support_duration", "unit": "day", "minimum": 30, "maximum": 28},
        )
        for component in malformed:
            with self.subTest(component=component):
                data = ledger()
                by_id(data["claims"], "lamb-partial-support")["interval_components"] = [component]
                with self.assertRaises(InputError):
                    validate_ledger(data)

        data = ledger()
        partridge = by_id(data["sources"], "partridge2017")
        partridge["interval_components"].append(partridge["interval_components"][0].copy())
        with self.assertRaisesRegex(InputError, "unique stable identifiers"):
            validate_ledger(data)

    def test_species_and_stage_extrapolation_rejected(self):
        data = ledger()
        by_id(data["claims"], "lamb-partial-support")["species"] = "human"
        with self.assertRaisesRegex(InputError, "changes its source species"):
            validate_ledger(data)

        data = ledger()
        by_id(data["claims"], "lamb-partial-support")["stage_ids"].append("complete-gestation")
        with self.assertRaisesRegex(InputError, "extends its source stage coverage"):
            validate_ledger(data)

    def test_announcements_and_regulator_discussion_cannot_be_trial_results(self):
        for claim_id in ("human-intended-use", "fetalife-announced-support", "human-aapt-governance-scope"):
            with self.subTest(claim_id=claim_id):
                data = ledger()
                by_id(data["claims"], claim_id)["status"] = "source_reported"
                with self.assertRaisesRegex(InputError, "upgrades its source class"):
                    validate_ledger(data)

    def test_proposed_human_benefits_and_complete_gestation_must_remain_gaps(self):
        for claim_id in sorted(PROTECTED_CLAIMS):
            with self.subTest(claim_id=claim_id):
                data = ledger()
                claim = by_id(data["claims"], claim_id)
                claim["status"] = "announced"
                claim["source_ids"] = ["fetalife2026"]
                with self.assertRaises(InputError):
                    validate_ledger(data)

                data2 = ledger()
                by_id(data2["claims"], claim_id)["species"] = "ovine fetal lamb"
                with self.assertRaisesRegex(InputError, "unassessed/undemonstrated"):
                    validate_ledger(data2)

                data3 = ledger()
                data3["claims"] = [c for c in data3["claims"] if c["id"] != claim_id]
                with self.assertRaisesRegex(InputError, "explicitly retain"):
                    validate_ledger(data3)

    def test_unknown_duplicate_and_missing_references_rejected(self):
        data = ledger()
        by_id(data["claims"], "lamb-partial-support")["source_ids"] = ["imaginary-source"]
        with self.assertRaises(InputError):
            validate_ledger(data)
        data = ledger()
        data["sources"].append(copy.deepcopy(by_id(data["sources"], "partridge2017")))
        with self.assertRaises(InputError):
            validate_ledger(data)
        data = ledger()
        by_id(data["claims"], "lamb-partial-support")["source_ids"] = []
        with self.assertRaises(InputError):
            validate_ledger(data)

    def test_ledger_report_does_not_overwrite_existing_directory(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory)
            protected = output / "keep.txt"
            protected.write_text("preserve", encoding="utf-8")
            with self.assertRaises(InputError):
                evidence_report(ROOT / "config/evidence.json", output)
            self.assertEqual(protected.read_text(encoding="utf-8"), "preserve")

    def test_json_duplicate_nonfinite_and_wrong_root_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "input.json"
            for value in ('{"value": NaN}', '{"id": 1, "id": 2}', '[1, 2]', '{broken'):
                path.write_text(value, encoding="utf-8")
                with self.assertRaises(InputError):
                    read_json(path)

    def test_malformed_status_types_and_dates_have_controlled_errors(self):
        for field in ("source", "claim", "requirement"):
            data = ledger()
            if field == "source":
                by_id(data["sources"], "partridge2017")["kind"] = []
            elif field == "claim":
                by_id(data["claims"], "lamb-partial-support")["status"] = []
            else:
                by_id(data["requirements"], "stage-continuity")["status"] = []
            with self.assertRaises(InputError):
                validate_ledger(data)
        data = ledger()
        data["reviewed_on"] = "20261006"
        with self.assertRaises(InputError):
            validate_ledger(data)

    def test_transition_edges_require_known_distinct_stages_and_explicit_states(self):
        data = ledger()
        by_id(data["transitions"], "preimplantation-to-interface")["to_stage_id"] = "missing-stage"
        with self.assertRaisesRegex(InputError, "two distinct known stage IDs"):
            validate_ledger(data)

        data = ledger()
        tr = by_id(data["transitions"], "preimplantation-to-interface")
        tr["to_stage_id"] = tr["from_stage_id"]
        with self.assertRaisesRegex(InputError, "two distinct known stage IDs"):
            validate_ledger(data)

        data = ledger()
        by_id(data["transitions"], "preimplantation-to-interface")["continuity_state"] = "likely"
        with self.assertRaisesRegex(InputError, "continuity_state"):
            validate_ledger(data)

    def test_transition_evidence_must_cover_both_stages_and_keep_source_class(self):
        data = ledger()
        transition = by_id(data["transitions"], "embryonic-to-fetal-support")
        transition.update({
            "species": "mouse postimplantation embryo",
            "source_ids": ["aguilera2021"],
            "claim_ids": ["mouse-embryonic-interval"],
            "unit_ids": ["embryo-1"],
            "source_locations": [{"source_id": "aguilera2021", "locator": "test locator"}],
            "continuity_state": "demonstrated",
        })
        by_id(data["claims"], "mouse-embryonic-interval")["unit_ids"] = ["embryo-1"]
        with self.assertRaisesRegex(InputError, "extends its claim stage coverage"):
            validate_ledger(data)

        data = ledger()
        transition = by_id(data["transitions"], "fetal-support-to-neonatal-transition")
        transition.update({
            "species": "ovine fetal lamb",
            "source_ids": ["fetalife2026"],
            "claim_ids": ["fetalife-announced-support"],
            "unit_ids": ["lamb-1"],
            "source_locations": [{"source_id": "fetalife2026", "locator": "test locator"}],
            "continuity_state": "demonstrated",
        })
        by_id(data["claims"], "fetalife-announced-support")["unit_ids"] = ["lamb-1"]
        with self.assertRaisesRegex(InputError, "cannot establish transition continuity"):
            validate_ledger(data)

    def test_reported_transition_units_must_be_explicitly_linked(self):
        data = ledger()
        transition = by_id(data["transitions"], "preimplantation-to-interface")
        transition["continuity_state"] = "demonstrated"
        transition["unit_ids"] = ["human-model-1"]
        with self.assertRaisesRegex(InputError, "unit IDs need linked claims"):
            validate_ledger(data)

        data = ledger()
        by_id(data["transitions"], "preimplantation-to-interface")["unit_ids"] = ["invented-unit"]
        with self.assertRaisesRegex(InputError, "cannot name unit IDs"):
            validate_ledger(data)

    def test_transition_sources_require_exact_one_to_one_locators(self):
        data = ledger()
        transition = by_id(data["transitions"], "preimplantation-to-interface")
        transition["source_locations"] = [{"source_id": "partridge2017", "locator": "test locator"}]
        with self.assertRaisesRegex(InputError, "exactly one source locator"):
            validate_ledger(data)

    def test_offline_atlas_svg_and_html_are_deterministic_complete_and_zero_network(self):
        data = ledger()
        svg1 = render_atlas_svg(data)
        svg2 = render_atlas_svg(data)
        self.assertEqual(svg1, svg2)
        html1 = render_atlas_html(data, svg1)
        html2 = render_atlas_html(data, svg2)
        self.assertEqual(html1, html2)

        # SVG must be well-formed XML with all geometry inside viewBox bounds.
        root = ET.fromstring(svg1)
        vw, vh = int(root.attrib["width"]), int(root.attrib["height"])
        for el in root.iter():
            tag = el.tag.split("}")[-1]
            if tag == "rect" and "x" in el.attrib and "y" in el.attrib:
                self.assertLessEqual(float(el.attrib["x"]) + float(el.attrib.get("width", 0)), vw)
                self.assertLessEqual(float(el.attrib["y"]) + float(el.attrib.get("height", 0)), vh)

        # Strict zero-network checks on both SVG and HTML.
        for label, payload in (("svg", svg1), ("html", html1)):
            stripped_ns = payload.replace("http://www.w3.org/2000/svg", "")
            self.assertNotIn("http://", stripped_ns, f"unexpected http:// in {label}")
            self.assertNotIn("https://", stripped_ns, f"unexpected https:// in {label}")
            self.assertNotIn("<link", payload.lower(), f"unexpected <link in {label}")
            self.assertNotIn("<img", payload.lower(), f"unexpected <img in {label}")
            self.assertNotIn("src=", payload.lower(), f"unexpected src= attribute in {label}")
            self.assertNotIn("@import", payload.lower(), f"unexpected @import in {label}")
            self.assertNotIn("fetch(", payload.lower(), f"unexpected fetch() in {label}")
            self.assertNotIn("xmlhttprequest", payload.lower(), f"unexpected XHR in {label}")
        self.assertNotIn("<script", svg1.lower())
        self.assertIn("Content-Security-Policy", html1)
        self.assertIn("default-src 'none'", html1)

        # All 54 sources, key boundaries, chasm, and protected gaps are rendered.
        for source in data["sources"]:
            self.assertIn(source["id"], svg1)
            self.assertIn(source["id"], html1)
        self.assertIn("UNBRIDGED HUMAN CHASM", svg1)
        self.assertIn("0 ex-utero", svg1)
        self.assertIn("Week 3", svg1)
        self.assertIn("Week 22", svg1)
        self.assertIn("UNDEMONSTRATED", svg1)
        self.assertIn("Week 3 → Week 22", html1)
        self.assertIn("owner_reviewed_external_pending", svg1)
        self.assertIn("owner_reviewed_external_pending", html1)

        # Byte-identical determinism across two published bundles.
        with tempfile.TemporaryDirectory() as directory:
            out1 = Path(directory) / "atlas1"
            out2 = Path(directory) / "atlas2"
            evidence_report(ROOT / "config/evidence.json", out1)
            evidence_report(ROOT / "config/evidence.json", out2)
            for fname in ("gestation_atlas.svg", "gestation_atlas.html", "sources.csv",
                          "evidence_report.json", "REPORT.md", "receipt.json"):
                self.assertEqual((out1 / fname).read_bytes(), (out2 / fname).read_bytes(), fname)

    def test_atlas_handles_narrow_layout_quoted_species_transition_states_and_custom_ledgers(self):
        # 1. Narrow 2-stage ledger with all 13 source kinds and 6 transitions must not overlap or overflow viewBox.
        narrow = ledger()
        narrow["stages"] = [s for s in narrow["stages"] if s["id"] in ("partial-fetal-support", "complete-gestation")]
        narrow["transitions"] = [
            {
                "id": f"tr-{i}",
                "from_stage_id": "partial-fetal-support",
                "to_stage_id": "complete-gestation",
                "species": "human",
                "continuity_state": "not_reported",
                "unit_ids": [],
                "source_ids": [],
                "claim_ids": [],
                "source_locations": [],
                "required_observation": "obs",
                "boundary": "bound",
            }
            for i in range(6)
        ]
        narrow["sources"] = [
            {
                "id": f"src-{i}",
                "title": f"Source {i} (2025)",
                "url": "https://example.org/s",
                "kind": k,
                "review_tier": "owner_reviewed_external_pending",
                "species": 'rabbit "quoted" <script>alert(1)</script> model' if i == 0 else "ovine fetal lamb",
                "interval": "test",
                "stage_ids": ["complete-gestation"] if i == 1 else ["partial-fetal-support"],
                "boundary": "bound",
            }
            for i, k in enumerate(sorted(SOURCE_KINDS))
        ]
        narrow["claims"] = [c for c in narrow["claims"] if c["id"] in PROTECTED_CLAIMS]
        for c in narrow["claims"]:
            c["stage_ids"] = ["complete-gestation"]
        narrow["requirements"] = [r for r in narrow["requirements"] if r["id"] == "stage-continuity"]
        validate_ledger(narrow)

        svg_n = render_atlas_svg(narrow)
        html_n = render_atlas_html(narrow, svg_n)
        root_n = ET.fromstring(svg_n)
        vw, vh = int(root_n.attrib["width"]), int(root_n.attrib["height"])
        legend_chip_bottoms = []
        col_header_ys = []
        for el in root_n.iter():
            tag = el.tag.split("}")[-1]
            if tag == "rect" and "x" in el.attrib and "y" in el.attrib:
                x = float(el.attrib["x"])
                y = float(el.attrib["y"])
                w = float(el.attrib.get("width", 0))
                h = float(el.attrib.get("height", 0))
                self.assertLessEqual(x + w, vw, f"rect overflows right viewBox: {(x, y, w, h)} vs {vw}")
                self.assertLessEqual(y + h, vh, f"rect overflows bottom viewBox: {(x, y, w, h)} vs {vh}")
                if h == 18:
                    legend_chip_bottoms.append(y + h)
                if el.attrib.get("fill") == "#243b53":
                    col_header_ys.append(y)
        self.assertLess(max(legend_chip_bottoms), min(col_header_ys))
        # Non-human source mapped to complete-gestation must not be silently dropped.
        self.assertIn("src-1", svg_n)
        # Quotes and tags inside HTML attributes must be properly escaped (&quot; / &lt;).
        self.assertIn('data-species="rabbit &quot;quoted&quot; &lt;script&gt;alert(1)&lt;/script&gt; model"', html_n)
        self.assertIn('<option value="rabbit &quot;quoted&quot; &lt;script&gt;alert(1)&lt;/script&gt; model">', html_n)
        # Non-human ledger must NOT fabricate Goh 2023 / Machrafi 2026 citations.
        narrow_summary = _build_atlas_summary(narrow)
        self.assertEqual(narrow_summary["human_unbridged_chasm"]["non_support_observational_snapshots_only"], [])
        self.assertNotIn("Goh 2023", svg_n)
        self.assertNotIn("Machrafi 2026", svg_n)

        # 2. Demonstrated & contradicted human transitions must render accurately (never hardcoded 0/5 or green contradicted).
        demo = ledger()
        demo["sources"].append({
            "id": "human_demo_src",
            "title": "Hypothetical Demo (2026)",
            "url": "https://example.org/demo",
            "kind": "peer_reviewed_human_clinical_cohort",
            "review_tier": "external_peer_reviewed",
            "species": "human",
            "interval": "test",
            "stage_ids": ["preimplantation", "implantation-interface", "postimplantation-embryonic"],
            "boundary": "test boundary",
        })
        demo["claims"].append({
            "id": "human-demo-claim",
            "text": "Hypothetical transition record.",
            "status": "source_reported",
            "species": "human",
            "interval": "test",
            "unit_ids": ["u1"],
            "stage_ids": ["preimplantation", "implantation-interface", "postimplantation-embryonic"],
            "source_ids": ["human_demo_src"],
            "boundary": "test boundary",
        })
        by_id(demo["transitions"], "preimplantation-to-interface").update({
            "continuity_state": "demonstrated",
            "unit_ids": ["u1"],
            "source_ids": ["human_demo_src"],
            "claim_ids": ["human-demo-claim"],
            "source_locations": [{"source_id": "human_demo_src", "locator": "Table 1"}],
        })
        by_id(demo["transitions"], "interface-to-embryonic-development").update({
            "continuity_state": "contradicted",
            "unit_ids": ["u1"],
            "source_ids": ["human_demo_src"],
            "claim_ids": ["human-demo-claim"],
            "source_locations": [{"source_id": "human_demo_src", "locator": "Table 2"}],
        })
        validate_ledger(demo)
        svg_d = render_atlas_svg(demo)
        html_d = render_atlas_html(demo, svg_d)
        self.assertIn("Human transitions: 1/5 demonstrated (1 contradicted)", svg_d)
        self.assertNotIn("Human transitions: 0/5 demonstrated", svg_d)
        self.assertIn('<div class="val">1 / 5</div>', html_d)
        self.assertIn("1 contradicted, 3 not_reported", html_d)
        self.assertNotIn("all not_reported", html_d)
        self.assertIn('<span class="ok-badge">demonstrated</span>', html_d)
        self.assertIn('<span class="warn-badge">contradicted</span>', html_d)
        # Contradicted transition box in SVG must use amber-orange (#fff4e6/#d9480f), never demonstrated green (#edf7eb).
        contra_idx = svg_d.index("interface-to-embryonic-development")
        contra_box = svg_d[contra_idx - 220 : contra_idx]
        self.assertIn("#fff4e6", contra_box)
        self.assertNotIn("#edf7eb", contra_box)


if __name__ == "__main__":
    unittest.main()
