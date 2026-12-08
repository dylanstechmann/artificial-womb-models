import copy
import json
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError, json_bytes, sha256
from wombmodels.bundle_verification import verify_bundle
from wombmodels.program_status import assess_register, publish_status, render_markdown
from local_evidence import requires_local_evidence


ROOT = Path(__file__).resolve().parents[1]


class ProgramStatusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.register = json.loads((ROOT / "config/program/roadmap.json").read_text(encoding="utf-8"))
        # Synthetic local planning evidence exercises integrity, never biological validity.
        raw = b"An accepted planning artifact for this isolated test.\n"
        (self.root / "planning.md").write_bytes(raw)
        self.ref = {"path": "planning.md", "sha256": sha256(raw)}
        for item in self.register["achievements"] + self.register["milestones"] + self.register["tasks"]:
            if item["status"] == "complete":
                item["evidence"] = [copy.deepcopy(self.ref)]
            elif item.get("evidence"):
                # Held or waiting items may cite real repository files; repoint them at
                # the synthetic artifact so integrity checks stay isolated from the tree.
                item["evidence"] = [copy.deepcopy(self.ref) for _ in item["evidence"]]

    def test_dependencies_do_not_advance_biological_gates(self):
        report = assess_register(self.register, self.root)
        available = {t["id"] for t in report["tasks"] if t["eligible_to_start"]}
        # The eligible set derives from the register's own declared statuses, so this
        # test tracks planning progress instead of rotting whenever a task completes.
        # Update the pinned structural spot-checks below in the same change as any
        # config/program/roadmap.json status or dependency edit.
        valid = report["completion_dependencies_valid"]
        expected = {item["id"] for item in self.register["tasks"]
                    if item["status"] == "ready"
                    and all(valid.get(dep, False) for dep in item["depends_on"])}
        self.assertEqual(available, expected)
        # Derived equality alone is near-tautological, so pin the substance too.
        # No task is ready: T17 (registered ready by D10 on 2026-10-17) was
        # completed the same day with its design pinned as evidence, the
        # D12 ladder rungs T18-T23 (including the second twin iteration)
        # were likewise registered complete same-day, and the downstream
        # D12 queue items T24 (acquisition specification feeding T08) and
        # T25 (the T08 reopen worksheet) were registered complete after
        # them. T26 records the 2026-10-22 numerical qualification as a
        # software contribution; biological gates remain open. T27 (D14,
        # software acceptance completed 2026-10-31) registers the reciprocal
        # damage-gated leak experiment as a completed software contribution:
        # its T23/T26 dependencies and stated regression acceptance checks
        # are satisfied, without establishing biological capability or
        # arbitrary-configuration numerical accuracy. T28 (D15, 2026-11-01)
        # completes the independent-sensor/freeze-fallback software experiment;
        # physical measurement and fault qualification remain unestablished.
        self.assertEqual({item["id"] for item in self.register["tasks"]
                          if item["status"] == "ready"}, set())
        # T15 was deferred on 2026-10-12 when the care/development track moved private.
        self.assertEqual(next(item for item in self.register["tasks"]
                              if item["id"] == "T15")["status"], "deferred")
        self.assertEqual(sorted(next(item for item in self.register["tasks"]
                                     if item["id"] == "T15")["depends_on"]), ["M01", "T12"])
        self.assertTrue(valid["M01"], "T15 depends on the verified baseline milestone")
        self.assertTrue(valid["T12"])
        numerical = next(item for item in self.register["tasks"] if item["id"] == "T26")
        self.assertEqual(numerical["status"], "complete")
        self.assertEqual(numerical["domain"], "software")
        self.assertEqual(numerical["depends_on"], ["T19", "T20", "T21", "T22", "T23", "T24"])
        self.assertTrue(valid["T26"])
        reciprocal = next(item for item in self.register["tasks"] if item["id"] == "T27")
        self.assertEqual(reciprocal["status"], "complete")
        self.assertEqual(reciprocal["domain"], "software")
        self.assertEqual(reciprocal["depends_on"], ["T23", "T26"])
        self.assertTrue(valid["T27"], "pinned software evidence and dependencies are valid")
        row = next(t for t in report["tasks"] if t["id"] == "T27")
        self.assertTrue(row["dependencies_satisfied"])
        self.assertFalse(row["eligible_to_start"])
        failover = next(item for item in self.register["tasks"] if item["id"] == "T28")
        self.assertEqual(failover["status"], "complete")
        self.assertEqual(failover["domain"], "software")
        self.assertEqual(failover["depends_on"], ["T21", "T26"])
        self.assertTrue(valid["T28"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T28")["eligible_to_start"])
        observability = next(item for item in self.register["tasks"] if item["id"] == "T32")
        self.assertEqual(observability["status"], "complete")
        self.assertEqual(observability["domain"], "software")
        self.assertEqual(observability["depends_on"], ["T31"])
        self.assertTrue(valid["T32"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T32")["eligible_to_start"])
        cue_div = next(item for item in self.register["tasks"] if item["id"] == "T33")
        self.assertEqual(cue_div["status"], "complete")
        self.assertEqual(cue_div["domain"], "software")
        self.assertEqual(cue_div["depends_on"], ["T23", "T26"])
        self.assertTrue(valid["T33"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T33")["eligible_to_start"])
        mech_cue = next(item for item in self.register["tasks"] if item["id"] == "T34")
        self.assertEqual(mech_cue["status"], "complete")
        self.assertEqual(mech_cue["domain"], "software")
        self.assertEqual(mech_cue["depends_on"], ["T23", "T26", "T33"])
        self.assertTrue(valid["T34"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T34")["eligible_to_start"])
        shunt_red = next(item for item in self.register["tasks"] if item["id"] == "T35")
        self.assertEqual(shunt_red["status"], "complete")
        self.assertEqual(shunt_red["domain"], "software")
        self.assertEqual(shunt_red["depends_on"], ["T23", "T26", "T33"])
        self.assertTrue(valid["T35"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T35")["eligible_to_start"])
        ovine = next(item for item in self.register["tasks"] if item["id"] == "T36")
        self.assertEqual(ovine["status"], "complete")
        self.assertEqual(ovine["domain"], "software")
        self.assertEqual(ovine["gate_id"], "G3")
        self.assertEqual(ovine["uncertainty_id"], "U05")
        self.assertEqual(ovine["depends_on"], ["T26", "T35"])
        self.assertTrue(valid["T36"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T36")["eligible_to_start"])
        ovine_ext = next(item for item in self.register["tasks"] if item["id"] == "T37")
        self.assertEqual(ovine_ext["status"], "complete")
        self.assertEqual(ovine_ext["domain"], "software")
        self.assertEqual(ovine_ext["gate_id"], "G3")
        self.assertEqual(ovine_ext["uncertainty_id"], "U05")
        self.assertEqual(ovine_ext["depends_on"], ["T36"])
        self.assertTrue(valid["T37"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T37")["eligible_to_start"])
        ovine_obs = next(item for item in self.register["tasks"] if item["id"] == "T38")
        self.assertEqual(ovine_obs["status"], "complete")
        self.assertEqual(ovine_obs["domain"], "software")
        self.assertEqual(ovine_obs["gate_id"], "G3")
        self.assertEqual(ovine_obs["uncertainty_id"], "U05")
        self.assertEqual(ovine_obs["depends_on"], ["T35", "T37"])
        self.assertTrue(valid["T38"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T38")["eligible_to_start"])
        ovine_hand = next(item for item in self.register["tasks"] if item["id"] == "T39")
        self.assertEqual(ovine_hand["status"], "complete")
        self.assertEqual(ovine_hand["domain"], "software")
        self.assertEqual(ovine_hand["gate_id"], "G3")
        self.assertEqual(ovine_hand["uncertainty_id"], "U05")
        self.assertEqual(ovine_hand["depends_on"], ["T37", "T38"])
        self.assertTrue(valid["T39"])
        self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T39")["eligible_to_start"])
        for row in report["tasks"]:
            if row["eligible_to_start"]:
                self.assertEqual(row["declared_status"], "ready")
                self.assertTrue(row["dependencies_satisfied"])
                self.assertEqual(row["unmet_dependencies"], "")
        self.assertEqual(report["gate_statuses"], self.register["gates"])
        self.assertEqual(report["biological_gate_updates"], 0)
        self.assertEqual(report["scientific_review"], "not_established_by_this_tool")
        self.assertTrue(report["evidence_integrity_matches"])

    @requires_local_evidence(
        "partial-source-interval-intake-cycle345",
        "usuda-terminal-development-cycle346",
        "schubert-amazeox-co2-equation-audit-cycle337",
        "eixarch-2023-group-outcomes-2026-10-11-cycle315",
        "eixarch-2023-group-outcomes-2026-10-11-cycle310",
        "program-scope-revision-2026-10-11",
    )
    def test_checked_in_register_matches_rendered_status_and_blocks_dependents(self):
        register = json.loads((ROOT / "config/program/roadmap.json").read_text(encoding="utf-8"))
        report = assess_register(register, ROOT)
        completed = {
            "T01", "T02", "T03", "T04", "T07", "T08", "T12", "T13",
            "T14", "T16", "T17", "T18", "T19", "T20", "T21", "T22",
            "T23", "T24", "T25", "T26", "T27", "T28", "T29", "T30", "T31", "T32", "T33", "T34", "T35", "T36", "T37", "T38", "T39",
        }
        self.assertEqual({item["id"] for item in register["tasks"]
                          if item["status"] == "complete"}, completed)
        self.assertEqual((ROOT / "PROGRAM_STATUS.md").read_bytes(),
                         render_markdown(register, report))
        self.assertIn("T29", {task["id"] for task in report["tasks"]})
        declared = next(task for task in register["tasks"] if task["id"] == "T29")
        self.assertEqual(declared["status"], "complete")
        self.assertEqual(declared["depends_on"], ["T28"])
        common_cause = next(task for task in report["tasks"] if task["id"] == "T29")
        self.assertEqual(common_cause["declared_status"], "complete")
        self.assertTrue(common_cause["dependencies_satisfied"])
        self.assertFalse(common_cause["eligible_to_start"])

    def test_stale_or_missing_completion_evidence_blocks_downstream_start(self):
        for missing in (False, True):
            with self.subTest(missing=missing):
                path = self.root / "planning.md"
                if missing:
                    path.unlink()
                else:
                    path.write_bytes(b"Changed after acceptance.\n")
                report = assess_register(self.register, self.root)
                self.assertFalse(report["evidence_integrity_matches"])
                # Stale or missing completion evidence blocks every dependent
                # start. No task is ready after T17 completed on 2026-10-17,
                # so nothing may start while historical evidence is broken.
                self.assertEqual({t["id"] for t in report["tasks"]
                                  if t["eligible_to_start"]}, set())
                self.assertEqual(report["biological_gate_updates"], 0)
                self.assertEqual(report["evidence_checks"][0]["status"],
                                 "missing" if missing else "changed_since_assessment")

    def test_completion_requires_pinned_evidence_and_explicit_release(self):
        task = self.register["tasks"][0]
        # Set both fields explicitly so the rule fires whatever the register already
        # declares; a completed item without pinned evidence is always rejected.
        task["status"] = "complete"
        task["evidence"] = []
        with self.assertRaisesRegex(InputError, "completed item"):
            assess_register(self.register, self.root)
        task["evidence"] = [copy.deepcopy(self.ref)]
        downstream = self.register["tasks"][1]
        downstream_id = downstream["id"]
        downstream["status"] = "waiting_dependency"
        report = assess_register(self.register, self.root)
        next_task = next(t for t in report["tasks"] if t["id"] == downstream_id)
        self.assertTrue(next_task["dependencies_satisfied"])
        self.assertFalse(next_task["eligible_to_start"])
        downstream["status"] = "ready"
        report = assess_register(self.register, self.root)
        self.assertTrue(next(t for t in report["tasks"]
                             if t["id"] == downstream_id)["eligible_to_start"])

    def test_dependency_cycle_and_malformed_ids_are_rejected(self):
        self.register["tasks"][0]["depends_on"] = ["T02"]
        with self.assertRaisesRegex(InputError, "cycle"):
            assess_register(self.register, self.root)
        self.register["tasks"][0]["depends_on"] = [{}]
        with self.assertRaisesRegex(InputError, "strings"):
            assess_register(self.register, self.root)

    def test_completed_descendant_cannot_bypass_unresolved_ancestor(self):
        ancestor, descendant, next_task = self.register["tasks"][0], self.register["tasks"][1], self.register["tasks"][3]
        descendant["status"] = "complete"
        descendant["evidence"] = [copy.deepcopy(self.ref)]
        next_task["status"] = "ready"
        for state in ("incomplete", "missing", "changed"):
            with self.subTest(state=state):
                ancestor["status"] = "ready" if state == "incomplete" else "complete"
                ancestor["evidence"] = [] if state == "incomplete" else [{
                    "path": "missing.md" if state == "missing" else "planning.md", "sha256": "0" * 64}]
                report = assess_register(self.register, self.root)
                self.assertTrue(report["completion_evidence_matches"]["T02"])
                self.assertFalse(report["completion_dependencies_valid"]["T02"])
                self.assertFalse(next(t for t in report["tasks"] if t["id"] == "T04")["eligible_to_start"])

    def test_nonfinite_or_boolean_effort_cannot_complete_a_timebox(self):
        for cap in (float("nan"), float("inf"), True, 0, 49):
            with self.subTest(cap=cap):
                self.register["tasks"][0]["agent_hour_cap"] = cap
                with self.assertRaisesRegex(InputError, "cap"):
                    assess_register(self.register, self.root)

    def test_evidence_cannot_escape_project_root(self):
        for path in ("../outside.md", "/outside.md", "C:/outside.md", "dir\\outside.md"):
            with self.subTest(path=path):
                self.register["milestones"][0]["evidence"][0]["path"] = path
                with self.assertRaisesRegex(InputError, "root"):
                    assess_register(self.register, self.root)

    def test_status_bundle_verifies_without_claiming_rerun_or_science(self):
        self.register["objective"] = "Owned ten-unit test system; no biology asserted by these synthetic files."
        register_path = self.root / "register.json"
        register_path.write_bytes(json_bytes(self.register))
        output = self.root / "status"
        receipt = publish_status(register_path, self.root, output)
        checked = verify_bundle(output, strict=True)
        self.assertTrue(checked["bytes_verified"], checked["errors"])
        self.assertEqual(checked["errors"], [])
        self.assertEqual(checked["reproduction"], "not_attempted")
        self.assertEqual(receipt["metadata"]["biological_gate_updates"], 0)
        self.assertEqual((output / "input_register.json").read_bytes(), register_path.read_bytes())
        view = (output / "PROGRAM_STATUS.md").read_text(encoding="utf-8")
        self.assertIn("not_established", view)
        self.assertIn("Pinned evidence matches", view)
        self.assertIn(self.register["objective"], view)
        self.assertNotIn("Eventual access for ten or more children", view)
        with self.assertRaisesRegex(InputError, "already exists"):
            publish_status(register_path, self.root, output)


if __name__ == "__main__":
    unittest.main()
