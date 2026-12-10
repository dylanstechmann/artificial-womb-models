"""Tests for the unified deterministic 90-day evidence & candidate-inventory audit rollup."""
import csv
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from wombmodels.artifacts import InputError
from wombmodels.bundle_verification import (
    DIMENSIONLESS_BUNDLE_KINDS,
    KNOWN_BUNDLE_KINDS,
    verify_bundle,
)
from wombmodels.cli import main
from wombmodels.inventory_audit import (
    FORBIDDEN_REDISTRIBUTION_EXTENSIONS,
    RESULT_KIND,
    _audit_roadmap_structure,
    _collect_identifiers,
    audit_inventory,
)

ROOT = Path(__file__).resolve().parents[1]


def _copy_tracked_evidence_tree(dest: Path):
    """Build a minimal isolated repo root containing only the tracked evidence surfaces."""
    shutil.copytree(ROOT / "config" / "observations", dest / "config" / "observations")
    shutil.copytree(ROOT / "config" / "source_inventories", dest / "config" / "source_inventories")
    shutil.copytree(ROOT / "config" / "perfusion_observations", dest / "config" / "perfusion_observations")
    shutil.copy2(ROOT / "config" / "evidence.json", dest / "config" / "evidence.json")
    shutil.copy2(ROOT / "EVIDENCE.md", dest / "EVIDENCE.md")


class InventoryAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.out = Path(cls.temp.name) / "audit"
        cls.receipt = audit_inventory(ROOT, cls.out)
        cls.report = json.loads((cls.out / "inventory_audit_report.json").read_bytes())

    def test_bundle_kind_is_known_and_not_labeled_dimensionless(self):
        self.assertIn(RESULT_KIND, KNOWN_BUNDLE_KINDS)
        self.assertNotIn(RESULT_KIND, DIMENSIONLESS_BUNDLE_KINDS)

    def test_audits_full_tracked_evidence_corpus_with_no_artifacts_dependency(self):
        counts = self.report["counts"]
        self.assertGreaterEqual(counts["observation_cards_valid"], 34)
        self.assertGreaterEqual(counts["total_observations"], 1714)
        self.assertGreaterEqual(counts["total_measurement_pairs"], 17)
        self.assertGreaterEqual(counts["total_cohort_coverage_records"], 248)
        self.assertGreaterEqual(counts["source_inventory_jsons"], 65)
        self.assertGreaterEqual(counts["perfusion_observation_jsons"], 4)
        self.assertGreaterEqual(counts["evidence_json_sources"], 5)
        self.assertGreaterEqual(counts["evidence_json_claims"], 8)
        self.assertEqual(counts["evidence_json_human_transitions"], 5)
        self.assertTrue(self.report["evidence_ledger_summary"]["all_human_transitions_not_reported"])
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertFalse(self.report["evidence_md_modified"])
        self.assertFalse(self.report["artifacts_directory_consulted"])
        self.assertEqual(self.report["scientific_review"], "not_established_by_this_tool")

        with (self.out / "observation_cards_summary.csv").open(encoding="utf-8", newline="") as fh:
            obs_csv = list(csv.DictReader(fh))
        self.assertEqual(len(obs_csv), counts["observation_cards_valid"])
        with (self.out / "source_inventories_summary.csv").open(encoding="utf-8", newline="") as fh:
            inv_csv = list(csv.DictReader(fh))
        self.assertEqual(len(inv_csv), counts["source_inventory_jsons"])

    def test_detects_preexisting_evidence_md_orphaned_table_rows_read_only(self):
        hygiene = self.report["evidence_ledger_summary"]["evidence_md_table_hygiene"]
        self.assertEqual(hygiene["primary_table_start_line"], 5)
        self.assertEqual(hygiene["primary_table_end_line"], 60)
        self.assertEqual(hygiene["orphaned_pipe_row_count"], 0)
        self.assertEqual(hygiene["orphaned_pipe_rows"], [])
        self.assertTrue(hygiene["clean_single_table"])

    def test_synthetic_evidence_md_flags_orphaned_pipe_rows_appended_after_prose(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "EVIDENCE.md").write_text(
                "# Evidence ledger\n\n"
                "| A | B |\n"
                "| --- | --- |\n"
                "| 1 | 2 |\n\n"
                "Narrative prose after the main table.\n"
                "| Orphan 1 | Outside |\n"
                "| Orphan 2 | Outside |\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            hygiene = rep["evidence_ledger_summary"]["evidence_md_table_hygiene"]
            self.assertEqual(hygiene["primary_table_start_line"], 3)
            self.assertEqual(hygiene["primary_table_end_line"], 5)
            self.assertEqual(hygiene["orphaned_pipe_row_count"], 2)
            self.assertEqual([r["line"] for r in hygiene["orphaned_pipe_rows"]], [8, 9])
            self.assertFalse(hygiene["clean_single_table"])

    def test_clean_evidence_md_reports_zero_orphaned_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "EVIDENCE.md").write_text(
                "# Evidence ledger\n\n| A | B |\n| --- | --- |\n| 1 | 2 |\n\nProse.\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            hygiene = rep["evidence_ledger_summary"]["evidence_md_table_hygiene"]
            self.assertEqual(hygiene["orphaned_pipe_row_count"], 0)
            self.assertTrue(hygiene["clean_single_table"])

    def test_rejects_falsely_promoted_candidate_inventory_without_publishing(self):
        for field, bad_val in (("human_review", "approved"), ("evidence_md_promoted", True)):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp) / "repo"
                _copy_tracked_evidence_tree(repo)
                target = repo / "config" / "source_inventories" / "loza_2026_human_placental_perfusion.json"
                data = json.loads(target.read_text(encoding="utf-8"))
                data[field] = bad_val
                target.write_text(json.dumps(data, indent=2), encoding="utf-8")
                out = Path(tmp) / "out"
                with self.assertRaises(InputError):
                    audit_inventory(repo, out)
                self.assertFalse(out.exists())

    def test_rejects_corrupt_observation_card_and_symlink_inventory_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo1"
            _copy_tracked_evidence_tree(repo)
            bad_obs = repo / "config" / "observations" / "song_2026_postimplantation_survival_candidate.json"
            bad_obs.write_text('{"schema_version": 999}', encoding="utf-8")
            out1 = Path(tmp) / "out1"
            with self.assertRaises(InputError):
                audit_inventory(repo, out1)
            self.assertFalse(out1.exists())

            repo2 = Path(tmp) / "repo2"
            _copy_tracked_evidence_tree(repo2)
            ext = Path(tmp) / "outside.json"
            ext.write_text("{}", encoding="utf-8")
            os.symlink(ext, repo2 / "config" / "source_inventories" / "zz_link.json")
            out2 = Path(tmp) / "out2"
            with self.assertRaisesRegex(InputError, "non-symlink"):
                audit_inventory(repo2, out2)
            self.assertFalse(out2.exists())

    def test_deterministic_publication_no_host_paths_and_exclusive_destination(self):
        with tempfile.TemporaryDirectory() as tmp:
            o1, o2 = Path(tmp) / "o1", Path(tmp) / "o2"
            audit_inventory(ROOT, o1)
            audit_inventory(ROOT, o2)
            for name in sorted(p.name for p in o1.iterdir()):
                raw1 = (o1 / name).read_bytes()
                self.assertEqual(raw1, (o2 / name).read_bytes(), name)
                self.assertNotIn(str(ROOT).encode("utf-8"), raw1, name)
            with self.assertRaisesRegex(InputError, "already exists"):
                audit_inventory(ROOT, o1)

    def test_cli_round_trip_and_strict_relocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "cli-audit"
            rc = main(["audit-inventory", "--root", str(ROOT), "--out", str(out)])
            self.assertEqual(rc, 0)
            moved = Path(tmp) / "relocated"
            shutil.copytree(out, moved)
            shutil.rmtree(out)
            checked = verify_bundle(moved, strict=True)
            self.assertTrue(checked["bytes_verified"], checked["errors"])
            self.assertIn("audit-inventory", checked["rerun_command"])
            self.assertTrue(
                any("does not establish" in line for line in checked["limits"]),
                checked["limits"],
            )

    def test_governance_checks_validate_document_map_roadmap_pins_and_cross_surface_ids(self):
        counts = self.report["counts"]
        self.assertGreaterEqual(
            counts["unique_dois_across_all_tracked_evidence"],
            counts["unique_dois_indexed_in_inventories"],
        )
        self.assertGreaterEqual(
            counts["unique_pmcids_across_all_tracked_evidence"],
            counts["unique_pmcids_indexed_in_inventories"],
        )
        gov = self.report["governance_checks"]
        doc_map = gov["document_map"]
        self.assertEqual(doc_map["status"], "audited")
        self.assertTrue(doc_map["clean"], doc_map)
        self.assertEqual(doc_map["missing_from_map"], [])
        self.assertEqual(doc_map["duplicate_links"], [])
        self.assertEqual(doc_map["broken_links"], [])

        roadmap = gov["roadmap_tracked_pins"]
        self.assertEqual(roadmap["status"], "audited")
        self.assertGreaterEqual(roadmap["tracked_pins_checked"], 105)
        self.assertEqual(roadmap["tracked_pins_matched"], roadmap["tracked_pins_checked"])
        self.assertTrue(roadmap["all_tracked_match"])
        self.assertEqual(roadmap["tracked_pin_mismatches"], [])
        self.assertGreaterEqual(roadmap["untracked_artifact_pins_skipped"], 9)
        self.assertEqual(roadmap["biological_clinical_gates_checked"], 6)
        self.assertEqual(roadmap["biological_gates_advanced"], 0)

        rm_struct = gov["roadmap_structure"]
        self.assertEqual(rm_struct["status"], "audited")
        self.assertTrue(rm_struct["clean"], rm_struct)
        self.assertTrue(rm_struct["dag_acyclic"])
        self.assertEqual(rm_struct["duplicate_ids"], [])
        self.assertEqual(rm_struct["errors"], [])
        self.assertGreaterEqual(rm_struct["unique_ids_checked"], 137)
        self.assertGreaterEqual(rm_struct["tasks_checked"], 39)
        self.assertLessEqual(rm_struct["max_agent_hour_cap_observed"], 48)
        self.assertGreaterEqual(rm_struct["assessment_date"], "2026-12-10")
        self.assertGreaterEqual(rm_struct["max_decision_log_date"], "2026-12-10")
        self.assertTrue(rm_struct["assessment_date_gte_max_decision_date"])

        schemas = gov["schemas"]
        self.assertEqual(schemas["status"], "audited")
        self.assertEqual(schemas["schema_count"], 4)
        self.assertEqual(
            schemas["schemas_checked"],
            [
                "cohort-coverage.schema.json",
                "developmental-observation.schema.json",
                "observation-dataset.schema.json",
                "phenotype-intake.schema.json",
            ],
        )
        self.assertEqual(schemas["enum_surfaces_checked"], 39)
        self.assertEqual(schemas["enum_mismatches"], [])
        self.assertTrue(schemas["clean"], schemas)

        manifest = json.loads((self.out / "inventory_audit_manifest.json").read_bytes())
        for name in schemas["schemas_checked"]:
            self.assertIn(f"schemas/{name}", manifest["files"])

        refs = gov["source_inventory_refs"]
        self.assertEqual(refs["status"], "audited")
        self.assertTrue(refs["clean"], refs)
        self.assertEqual(refs["missing_refs"], [])
        self.assertGreaterEqual(refs["checked_refs"], 179)

        perf_refs = gov["perfusion_observation_refs"]
        self.assertEqual(perf_refs["status"], "audited")
        self.assertTrue(perf_refs["clean"], perf_refs)
        self.assertEqual(perf_refs["missing_refs"], [])
        self.assertGreaterEqual(perf_refs["checked_refs"], 14)

        non_redist = gov["non_redistribution"]
        self.assertEqual(non_redist["status"], "audited")
        self.assertTrue(non_redist["clean"], non_redist)
        self.assertEqual(non_redist["forbidden_files"], [])
        self.assertGreater(non_redist["scanned_files"], 0)
        self.assertGreaterEqual(len(non_redist["forbidden_extensions"]), 22)
        self.assertEqual(set(non_redist["forbidden_extensions"]), set(FORBIDDEN_REDISTRIBUTION_EXTENSIONS))
        self.assertTrue(
            {
                ".7z", ".doc", ".gz", ".ods", ".ppt", ".pptx", ".rar", ".tar", ".tgz",
                ".stl", ".soft", ".pzfx", ".fastq", ".bam", ".mtx", ".h5ad",
            }
            <= set(non_redist["forbidden_extensions"])
        )

        md_links = gov["markdown_links"]
        self.assertEqual(md_links["status"], "audited")
        self.assertTrue(md_links["clean"], md_links)
        self.assertEqual(md_links["broken_links"], [])
        self.assertGreaterEqual(md_links["checked_docs"], 123)
        self.assertGreater(md_links["checked_links"], 0)
        self.assertGreaterEqual(md_links["checked_anchors"], 9)

        cli_parity = gov["cli_readme_parity"]
        self.assertEqual(cli_parity["status"], "audited")
        self.assertTrue(cli_parity["clean"], cli_parity)
        self.assertEqual(cli_parity["missing_from_readme"], [])
        self.assertEqual(cli_parity["extra_in_readme"], [])
        self.assertGreaterEqual(cli_parity["cli_command_count"], 92)
        self.assertEqual(cli_parity["readme_command_count"], cli_parity["cli_command_count"])

        self.assertFalse(self.report["artifacts_directory_consulted"])

    def _assert_no_host_paths_in_bundle(self, bundle_dir: Path, *forbidden_roots: Path):
        for p in sorted(bundle_dir.iterdir()):
            if p.is_file():
                raw = p.read_bytes()
                for root_path in forbidden_roots:
                    self.assertNotIn(str(root_path).encode("utf-8"), raw, p.name)

    def test_minimal_tree_omits_optional_governance_files_cleanly(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "minimal"
            _copy_tracked_evidence_tree(repo)
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            gov = rep["governance_checks"]
            self.assertEqual(gov["document_map"], {"status": "not_present_in_root"})
            self.assertEqual(gov["roadmap_tracked_pins"], {"status": "not_present_in_root"})
            self.assertEqual(gov["roadmap_structure"], {"status": "not_present_in_root"})
            self.assertEqual(gov["schemas"], {"status": "not_present_in_root"})
            self.assertEqual(gov["cli_readme_parity"], {"status": "not_present_in_root"})
            self.assertEqual(gov["non_redistribution"]["status"], "audited")
            self.assertTrue(gov["non_redistribution"]["clean"], gov["non_redistribution"])
            self.assertEqual(gov["source_inventory_refs"]["status"], "audited")
            self.assertEqual(gov["markdown_links"]["status"], "audited")
            self.assertFalse(gov["markdown_links"]["clean"], gov["markdown_links"])
            self.assertTrue(gov["markdown_links"]["broken_links"], gov["markdown_links"])
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

            # Minimal tree with a self-contained inventory stays clean across all active checks.
            repo_clean = Path(tmp) / "minimal_clean"
            _copy_tracked_evidence_tree(repo_clean)
            (repo_clean / "EVIDENCE.md").write_text("# Evidence\n", encoding="utf-8")
            for p in list((repo_clean / "config" / "source_inventories").glob("*.json")):
                p.unlink()
            (repo_clean / "config" / "source_inventories" / "minimal_candidate.json").write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "audit_report": "EVIDENCE.md",
                    "assessment_path": "artifacts/untracked_ignored.json",
                }),
                encoding="utf-8",
            )
            out_clean = Path(tmp) / "out_clean"
            audit_inventory(repo_clean, out_clean)
            rep_clean = json.loads((out_clean / "inventory_audit_report.json").read_bytes())
            gov_clean = rep_clean["governance_checks"]
            self.assertEqual(gov_clean["cli_readme_parity"], {"status": "not_present_in_root"})
            self.assertTrue(gov_clean["non_redistribution"]["clean"], gov_clean["non_redistribution"])
            self.assertTrue(gov_clean["source_inventory_refs"]["clean"], gov_clean["source_inventory_refs"])
            self.assertTrue(gov_clean["markdown_links"]["clean"], gov_clean["markdown_links"])
            self._assert_no_host_paths_in_bundle(out_clean, repo_clean, ROOT)

    def test_governance_checks_detect_unindexed_doc_mutated_pin_and_reject_gate_advancement(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "DOCUMENT_MAP.md").write_text(
                "# Map\n\n| Doc |\n| --- |\n| [EVIDENCE.md](EVIDENCE.md) |\n",
                encoding="utf-8",
            )
            (repo / "ORPHAN_ROOT_NOTE.md").write_text("# Orphan\n", encoding="utf-8")
            (repo / "config" / "program").mkdir(parents=True)
            roadmap = {
                "gates": [
                    {"id": "G2", "domain": "biological", "status": "not_established"},
                    {"id": "G5", "domain": "clinical", "status": "unassessed"},
                ],
                "achievements": [
                    {
                        "id": "A01",
                        "evidence": [
                            {"path": "EVIDENCE.md", "sha256": "0" * 64},
                            {"path": "artifacts/ignored/fake.json", "sha256": "f" * 64},
                        ],
                    }
                ],
            }
            (repo / "config" / "program" / "roadmap.json").write_text(json.dumps(roadmap), encoding="utf-8")
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            dm = rep["governance_checks"]["document_map"]
            self.assertFalse(dm["clean"])
            self.assertEqual(dm["missing_from_map"], ["ORPHAN_ROOT_NOTE.md"])
            rm = rep["governance_checks"]["roadmap_tracked_pins"]
            self.assertFalse(rm["all_tracked_match"])
            self.assertEqual(rm["tracked_pins_checked"], 1)
            self.assertEqual(rm["tracked_pins_matched"], 0)
            self.assertEqual(rm["untracked_artifact_pins_skipped"], 1)
            self.assertEqual(rm["tracked_pin_mismatches"][0]["status"], "hash_mismatch")

            # Unauthorized biological gate advancement must raise InputError without publishing
            roadmap["gates"][0]["status"] = "established"
            (repo / "config" / "program" / "roadmap.json").write_text(json.dumps(roadmap), encoding="utf-8")
            bad_out = Path(tmp) / "bad-gate"
            with self.assertRaisesRegex(InputError, "non-baseline status"):
                audit_inventory(repo, bad_out)
            self.assertFalse(bad_out.exists())

    def test_schemas_audit_detects_enum_drift_and_rejects_symlink_or_malformed_schema_without_publishing(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Enum drift in copied schemas/ is reported cleanly
            repo1 = Path(tmp) / "repo_drift"
            _copy_tracked_evidence_tree(repo1)
            shutil.copytree(ROOT / "schemas", repo1 / "schemas")
            dev_obs_path = repo1 / "schemas" / "developmental-observation.schema.json"
            dev_obs = json.loads(dev_obs_path.read_text(encoding="utf-8"))
            dev_obs["properties"]["species"]["enum"].append("unregistered_drift_species")
            dev_obs_path.write_text(json.dumps(dev_obs, indent=2), encoding="utf-8")

            out1 = Path(tmp) / "out_drift"
            audit_inventory(repo1, out1)
            rep1 = json.loads((out1 / "inventory_audit_report.json").read_bytes())
            schemas1 = rep1["governance_checks"]["schemas"]
            self.assertEqual(schemas1["status"], "audited")
            self.assertFalse(schemas1["clean"])
            self.assertEqual(len(schemas1["enum_mismatches"]), 1)
            self.assertEqual(schemas1["enum_mismatches"][0]["schema"], "developmental-observation.schema.json")
            self.assertEqual(schemas1["enum_mismatches"][0]["extra_in_schema"], ["unregistered_drift_species"])

            # 2. Malformed schema JSON raises InputError without publishing
            repo2 = Path(tmp) / "repo_malformed"
            _copy_tracked_evidence_tree(repo2)
            shutil.copytree(ROOT / "schemas", repo2 / "schemas")
            (repo2 / "schemas" / "phenotype-intake.schema.json").write_text("{not valid json", encoding="utf-8")
            out2 = Path(tmp) / "out_malformed"
            with self.assertRaises(InputError):
                audit_inventory(repo2, out2)
            self.assertFalse(out2.exists())

            # 3. Symlinked schema file raises InputError without publishing
            repo3 = Path(tmp) / "repo_symlink"
            _copy_tracked_evidence_tree(repo3)
            shutil.copytree(ROOT / "schemas", repo3 / "schemas")
            target_schema = repo3 / "schemas" / "cohort-coverage.schema.json"
            ext_schema = Path(tmp) / "outside_schema.json"
            ext_schema.write_bytes(target_schema.read_bytes())
            target_schema.unlink()
            os.symlink(ext_schema, target_schema)
            out3 = Path(tmp) / "out_symlink"
            with self.assertRaisesRegex(InputError, "non-symlink"):
                audit_inventory(repo3, out3)
            self.assertFalse(out3.exists())

    def test_source_inventory_refs_reports_missing_relative_and_rejects_traversal_or_non_string(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Missing relative audit_report -> clean=False, missing_refs non-empty, no host path leak
            repo_missing = Path(tmp) / "repo_missing"
            _copy_tracked_evidence_tree(repo_missing)
            for p in list((repo_missing / "config" / "source_inventories").glob("*.json")):
                p.unlink()
            inv_path = repo_missing / "config" / "source_inventories" / "test_candidate.json"
            inv_path.write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "audit_report": "docs/missing_audit_report.md",
                }),
                encoding="utf-8",
            )
            out_missing = Path(tmp) / "out_missing"
            audit_inventory(repo_missing, out_missing)
            rep_missing = json.loads((out_missing / "inventory_audit_report.json").read_bytes())
            refs = rep_missing["governance_checks"]["source_inventory_refs"]
            self.assertEqual(refs["status"], "audited")
            self.assertFalse(refs["clean"])
            self.assertEqual(refs["checked_refs"], 1)
            self.assertEqual(len(refs["missing_refs"]), 1)
            self.assertIn("docs/missing_audit_report.md", json.dumps(refs["missing_refs"]))
            self._assert_no_host_paths_in_bundle(out_missing, repo_missing, ROOT)

            # 2. Parent traversal (..) raises InputError before publishing
            inv_path.write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "audit_report": "../outside.md",
                }),
                encoding="utf-8",
            )
            out_traversal = Path(tmp) / "out_traversal"
            with self.assertRaises(InputError):
                audit_inventory(repo_missing, out_traversal)
            self.assertFalse(out_traversal.exists())

            # 3. Non-string path reference raises InputError before publishing
            inv_path.write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "audit_report": 123,
                }),
                encoding="utf-8",
            )
            out_nonstring = Path(tmp) / "out_nonstring"
            with self.assertRaises(InputError):
                audit_inventory(repo_missing, out_nonstring)
            self.assertFalse(out_nonstring.exists())

            # 4. artifacts/../ traversal must not bypass parent-traversal guard
            inv_path.write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "audit_report": "artifacts/../etc/passwd",
                }),
                encoding="utf-8",
            )
            out_art_trav = Path(tmp) / "out_art_trav"
            with self.assertRaises(InputError):
                audit_inventory(repo_missing, out_art_trav)
            self.assertFalse(out_art_trav.exists())

    def test_non_redistribution_flags_tracked_dir_artifacts_and_ignores_artifacts_and_tmp(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Injected .xml / .xlsx in docs/ and src/ -> clean=False, relative paths listed
            repo_bad = Path(tmp) / "repo_bad"
            _copy_tracked_evidence_tree(repo_bad)
            (repo_bad / "docs").mkdir()
            (repo_bad / "docs" / "leaked.xml").write_text("<jats/>\n", encoding="utf-8")
            (repo_bad / "src").mkdir()
            (repo_bad / "src" / "sheet.xlsx").write_bytes(b"PK\x03\x04")
            out_bad = Path(tmp) / "out_bad"
            audit_inventory(repo_bad, out_bad)
            rep_bad = json.loads((out_bad / "inventory_audit_report.json").read_bytes())
            nr_bad = rep_bad["governance_checks"]["non_redistribution"]
            self.assertEqual(nr_bad["status"], "audited")
            self.assertFalse(nr_bad["clean"])
            self.assertEqual(sorted(nr_bad["forbidden_files"]), ["docs/leaked.xml", "src/sheet.xlsx"])
            self._assert_no_host_paths_in_bundle(out_bad, repo_bad, ROOT)

            # 2. artifacts/foo.xml and tmp/bar.pdf are ignored -> clean=True
            repo_ignored = Path(tmp) / "repo_ignored"
            _copy_tracked_evidence_tree(repo_ignored)
            (repo_ignored / "artifacts").mkdir()
            (repo_ignored / "artifacts" / "foo.xml").write_text("<jats/>\n", encoding="utf-8")
            (repo_ignored / "tmp").mkdir()
            (repo_ignored / "tmp" / "bar.pdf").write_bytes(b"%PDF-1.4\n")
            out_ignored = Path(tmp) / "out_ignored"
            audit_inventory(repo_ignored, out_ignored)
            rep_ignored = json.loads((out_ignored / "inventory_audit_report.json").read_bytes())
            nr_ignored = rep_ignored["governance_checks"]["non_redistribution"]
            self.assertEqual(nr_ignored["status"], "audited")
            self.assertTrue(nr_ignored["clean"], nr_ignored)
            self.assertEqual(nr_ignored["forbidden_files"], [])
            self.assertFalse(rep_ignored["artifacts_directory_consulted"])

    def test_markdown_links_flags_broken_relative_links_and_ignores_fenced_artifacts_and_https(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Broken relative link in docs/note.md -> clean=False, broken_links non-empty
            repo_broken = Path(tmp) / "repo_broken"
            _copy_tracked_evidence_tree(repo_broken)
            (repo_broken / "EVIDENCE.md").write_text("# Evidence\n", encoding="utf-8")
            (repo_broken / "docs").mkdir()
            (repo_broken / "docs" / "note.md").write_text(
                "# Note\n\nSee [missing target](does_not_exist.md).\n",
                encoding="utf-8",
            )
            out_broken = Path(tmp) / "out_broken"
            audit_inventory(repo_broken, out_broken)
            rep_broken = json.loads((out_broken / "inventory_audit_report.json").read_bytes())
            ml_broken = rep_broken["governance_checks"]["markdown_links"]
            self.assertEqual(ml_broken["status"], "audited")
            self.assertFalse(ml_broken["clean"])
            self.assertEqual(len(ml_broken["broken_links"]), 1, ml_broken["broken_links"])
            self.assertIn("does_not_exist.md", json.dumps(ml_broken["broken_links"]))
            self._assert_no_host_paths_in_bundle(out_broken, repo_broken, ROOT)

            # 2. Fenced code blocks, artifacts/, and https:// links are ignored -> clean=True
            repo_ok = Path(tmp) / "repo_ok"
            _copy_tracked_evidence_tree(repo_ok)
            (repo_ok / "EVIDENCE.md").write_text("# Evidence\n", encoding="utf-8")
            (repo_ok / "GUIDE.md").write_text(
                "# Guide\n\n"
                "```markdown\n"
                "[ignored in fence](nonexistent_in_fence.md)\n"
                "```\n\n"
                "Also `[inline code](nonexistent_inline.md)` and "
                "[artifact](artifacts/ignored.xml) and "
                "[remote](https://example.com/missing) and "
                "[ledger](EVIDENCE.md).\n",
                encoding="utf-8",
            )
            out_ok = Path(tmp) / "out_ok"
            audit_inventory(repo_ok, out_ok)
            rep_ok = json.loads((out_ok / "inventory_audit_report.json").read_bytes())
            ml_ok = rep_ok["governance_checks"]["markdown_links"]
            self.assertEqual(ml_ok["status"], "audited")
            self.assertTrue(ml_ok["clean"], ml_ok)
            self.assertEqual(ml_ok["broken_links"], [])

            # 3. artifacts/../etc/passwd traversal in markdown link must be flagged
            (repo_ok / "GUIDE.md").write_text(
                "# Guide\n\nEscape [passwd](artifacts/../etc/passwd).\n",
                encoding="utf-8",
            )
            out_art_esc = Path(tmp) / "out_art_esc"
            audit_inventory(repo_ok, out_art_esc)
            rep_art_esc = json.loads((out_art_esc / "inventory_audit_report.json").read_bytes())
            ml_art_esc = rep_art_esc["governance_checks"]["markdown_links"]
            self.assertEqual(ml_art_esc["status"], "audited")
            self.assertFalse(ml_art_esc["clean"])
            self.assertTrue(ml_art_esc["broken_links"])
            self.assertIn("artifacts/../etc/passwd", json.dumps(ml_art_esc["broken_links"]))

    def test_cli_readme_parity_detects_drift_and_missing_command_reference_section(self):
        with tempfile.TemporaryDirectory() as tmp:
            # 1. Missing and extra rows in README.md -> clean=False
            repo_drift = Path(tmp) / "repo_drift"
            _copy_tracked_evidence_tree(repo_drift)
            readme_text = (ROOT / "README.md").read_text(encoding="utf-8")
            drifted_lines = [
                line for line in readme_text.splitlines(keepends=True)
                if not line.startswith("| `simulate` |")
            ]
            drifted = "".join(drifted_lines).replace(
                "### Source audits and intake notes",
                "| `bogus-phantom-command` | Phantom command | none |\n\n### Source audits and intake notes",
                1,
            )
            (repo_drift / "README.md").write_text(drifted, encoding="utf-8")
            out_drift = Path(tmp) / "out_drift"
            audit_inventory(repo_drift, out_drift)
            rep_drift = json.loads((out_drift / "inventory_audit_report.json").read_bytes())
            parity_drift = rep_drift["governance_checks"]["cli_readme_parity"]
            self.assertEqual(parity_drift["status"], "audited")
            self.assertFalse(parity_drift["clean"])
            self.assertIn("simulate", parity_drift["missing_from_readme"])
            self.assertIn("bogus-phantom-command", parity_drift["extra_in_readme"])
            self._assert_no_host_paths_in_bundle(out_drift, repo_drift, ROOT)

            # 2. README.md missing ### Command reference section -> clean=False, no ValueError
            repo_no_sec = Path(tmp) / "repo_no_sec"
            _copy_tracked_evidence_tree(repo_no_sec)
            (repo_no_sec / "README.md").write_text("# Incomplete README\n\nNo table.\n", encoding="utf-8")
            out_no_sec = Path(tmp) / "out_no_sec"
            audit_inventory(repo_no_sec, out_no_sec)
            rep_no_sec = json.loads((out_no_sec / "inventory_audit_report.json").read_bytes())
            parity_no_sec = rep_no_sec["governance_checks"]["cli_readme_parity"]
            self.assertEqual(parity_no_sec["status"], "audited")
            self.assertFalse(parity_no_sec["clean"])

    def test_doi_extraction_handles_balanced_parens_query_tails_and_iso_26324_case_normalization(self):
        sample = {
            "elsevier_1": "See https://doi.org/10.1016/0002-9378(60)90367-7.",
            "elsevier_2": "(ref: 10.1016/0029-7844(96)00056-7)",
            "query_amp": "https://journals.plos.org/plosone/article/file?id=10.1371/journal.pone.0185760&type=printable",
            "query_qmark": "https://example.org/10.1000/test-doi?version=2",
            "fragment_hash": "https://doi.org/10.1000/frag-doi#section3",
            "case_upper": "10.1097/MAT.0000000000001862",
            "case_lower": "10.1097/mat.0000000000001862",
            "backticks": "See `10.1038/s41390-025-04557-1` for details",
            "braces": "{10.3390/children13091135}",
            "numeric_prefix_non_doi": "ratio 210.1234/5678 and v10.9999/notdoi",
        }
        dois: set[str] = set()
        pmcids: set[str] = set()
        _collect_identifiers(sample, dois, pmcids)
        self.assertEqual(
            dois,
            {
                "10.1016/0002-9378(60)90367-7",
                "10.1016/0029-7844(96)00056-7",
                "10.1371/journal.pone.0185760",
                "10.1000/test-doi",
                "10.1000/frag-doi",
                "10.1097/mat.0000000000001862",
                "10.1038/s41390-025-04557-1",
                "10.3390/children13091135",
            },
        )
        # Verify zero corrupted query-tail or truncated-paren DOIs across the live tracked corpus.
        corpus_dois: set[str] = set()
        for subdir in ("config/observations", "config/source_inventories", "config/perfusion_observations"):
            for p in sorted((ROOT / subdir).glob("*.json")):
                _collect_identifiers(json.loads(p.read_text(encoding="utf-8")), corpus_dois, set())
        for doi in corpus_dois:
            self.assertEqual(doi, doi.lower(), doi)
            self.assertNotIn("&", doi)
            self.assertNotIn("?", doi)
            self.assertNotIn("#", doi)
            self.assertEqual(doi.count("("), doi.count(")"), doi)

    def test_internal_refs_support_list_values_suffix_stripping_perfusion_and_exclude_external_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "src" / "wombmodels").mkdir(parents=True)
            (repo / "src" / "wombmodels" / "helper.py").write_text("def check(): pass\n", encoding="utf-8")
            shutil.copytree(ROOT / "schemas", repo / "schemas")
            for p in list((repo / "config" / "source_inventories").glob("*.json")):
                p.unlink()
            for p in list((repo / "config" / "perfusion_observations").glob("*.json")):
                p.unlink()
            (repo / "config" / "source_inventories" / "v5_refs.json").write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "contract_path": "schemas/observation-dataset.schema.json#/properties/measurement_pairs",
                    "validator": "src/wombmodels/helper.py::check",
                    "validators": ["src/wombmodels/helper.py", "src/wombmodels/helper.py::check"],
                    "code_review": {
                        "files_inspected": [{"path": "Analysis/upstream_only.R"}]
                    },
                    "segmentation_code_qualification": {
                        "content_inspected": ["src/threshold_segmentation.py"]
                    },
                }),
                encoding="utf-8",
            )
            (repo / "config" / "perfusion_observations" / "p1.json").write_text(
                json.dumps({
                    "validator": "src/wombmodels/helper.py::check",
                    "derived_summary_file": "config/perfusion_observations/missing_table.csv",
                }),
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            inv_refs = rep["governance_checks"]["source_inventory_refs"]
            self.assertTrue(inv_refs["clean"], inv_refs)
            self.assertEqual(inv_refs["checked_refs"], 4)
            perf_refs = rep["governance_checks"]["perfusion_observation_refs"]
            self.assertFalse(perf_refs["clean"])
            self.assertEqual(perf_refs["checked_refs"], 2)
            self.assertEqual(len(perf_refs["missing_refs"]), 1)
            self.assertIn("missing_table.csv", perf_refs["missing_refs"][0]["path"])
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

            # Traversal before ::symbol must still raise InputError before publishing
            (repo / "config" / "source_inventories" / "v5_refs.json").write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "validator": "../escape.py::fn",
                }),
                encoding="utf-8",
            )
            out_bad = Path(tmp) / "out_bad"
            with self.assertRaises(InputError):
                audit_inventory(repo, out_bad)
            self.assertFalse(out_bad.exists())

            # Intermediate directory symlink inside repo root must raise InputError before publishing
            os.symlink(repo / "src" / "wombmodels", repo / "src_link")
            (repo / "config" / "source_inventories" / "v5_refs.json").write_text(
                json.dumps({
                    "review_status": "candidate",
                    "human_review": "pending",
                    "evidence_md_promoted": False,
                    "validators": ["src_link/helper.py::check"],
                }),
                encoding="utf-8",
            )
            out_symlink_dir = Path(tmp) / "out_symlink_dir"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_inventory(repo, out_symlink_dir)
            self.assertFalse(out_symlink_dir.exists())

    def test_roadmap_structure_catches_duplicate_ids_cycles_unknown_refs_and_overcap_without_reading_artifacts(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "config" / "program").mkdir(parents=True)
            bad_roadmap = {
                "gates": [
                    {"id": "G1", "domain": "planning", "status": "defined"},
                    {"id": "G2", "domain": "biological", "status": "not_established"},
                ],
                "uncertainties": [{"id": "U01"}],
                "milestones": [{"id": "M01", "gate_id": "G99"}, {"id": "M02"}],
                "tasks": [
                    {
                        "id": "T01",
                        "gate_id": "G1",
                        "uncertainty_id": "U01",
                        "agent_hour_cap": 60,
                        "depends_on": ["T02"],
                    },
                    {
                        "id": "T02",
                        "gate_id": "G88",
                        "uncertainty_id": "U99",
                        "agent_hour_cap": True,
                        "depends_on": ["T01", "M99"],
                    },
                    {
                        "id": "T03",
                        "gate_id": "G1",
                        "uncertainty_id": "U01",
                        "agent_hour_cap": 0,
                        "depends_on": ["T03"],
                    },
                ],
                "decision_log": [{"id": "T01"}],
            }
            (repo / "config" / "program" / "roadmap.json").write_text(
                json.dumps(bad_roadmap), encoding="utf-8"
            )
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            self.assertFalse(rep["artifacts_directory_consulted"])
            rs = rep["governance_checks"]["roadmap_structure"]
            self.assertEqual(rs["status"], "audited")
            self.assertFalse(rs["clean"])
            self.assertFalse(rs["dag_acyclic"])
            self.assertEqual(rs["duplicate_ids"], ["T01"])
            joined = " | ".join(rs["errors"])
            self.assertIn("duplicate id T01", joined)
            self.assertIn("unknown gate_id 'G99'", joined)
            self.assertIn("milestone M02 references unknown gate_id None", joined)
            self.assertIn("unknown gate_id 'G88'", joined)
            self.assertIn("unknown uncertainty_id 'U99'", joined)
            self.assertIn("invalid agent_hour_cap 60", joined)
            self.assertIn("invalid agent_hour_cap True", joined)
            self.assertIn("invalid agent_hour_cap 0", joined)
            self.assertIn("unknown dependency 'M99'", joined)
            self.assertIn("task dependency cycle detected: T01 -> T02 -> T01", joined)
            self.assertIn("task dependency cycle detected: T03 -> T03", joined)
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

            # Intermediate symlink inside roadmap.json tracked pin must raise InputError without publishing
            (repo / "real_dir").mkdir()
            (repo / "real_dir" / "pinned.txt").write_text("ok\n", encoding="utf-8")
            os.symlink(repo / "real_dir", repo / "pin_link_dir")
            bad_pin_roadmap = {
                "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
                "decision_log": [
                    {"id": "D01", "evidence": [{"path": "pin_link_dir/pinned.txt", "sha256": "0" * 64}]}
                ],
            }
            (repo / "config" / "program" / "roadmap.json").write_text(
                json.dumps(bad_pin_roadmap), encoding="utf-8"
            )
            out_pin_sym = Path(tmp) / "out_pin_sym"
            with self.assertRaisesRegex(InputError, "symlink"):
                audit_inventory(repo, out_pin_sym)
            self.assertFalse(out_pin_sym.exists())

    def test_markdown_links_audits_config_program_readme_and_internal_anchor_slugs(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "EVIDENCE.md").write_text(
                "# Evidence Ledger\n\n"
                "## Summary Section\n\n"
                "## `audit_inventory` v5\n\n"
                "## Heading with <code>html_tag</code>\n\n"
                "## Dup\n\n## Dup 1\n\n## Dup\n\n"
                "~~~markdown\n# Fake Tilde Heading\n~~~\n",
                encoding="utf-8",
            )
            (repo / "doc_(v1).md").write_text("# Balanced Parens\n", encoding="utf-8")
            (repo / "helper.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "GUIDE.md").write_text(
                "# Guide Title\n\n"
                "See [self](#guide-title), [cross](EVIDENCE.md#summary-section), "
                "[underscore](EVIDENCE.md#audit_inventory-v5), "
                "[html](EVIDENCE.md#heading-with-html_tag), "
                "[dup](EVIDENCE.md#dup-2), "
                "[paren](doc_(v1).md), "
                "[py](helper.py#L1), "
                "[fake-tilde](EVIDENCE.md#fake-tilde-heading), "
                "[bad self](#does-not-exist), and [bad cross](EVIDENCE.md#wrong-heading).\n",
                encoding="utf-8",
            )
            (repo / "config" / "program").mkdir(parents=True)
            (repo / "config" / "program" / "README.md").write_text(
                "# Program Workflow\n\nSee [ledger](../../EVIDENCE.md) and [missing](../../NO_SUCH_DOC.md).\n",
                encoding="utf-8",
            )
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            ml = rep["governance_checks"]["markdown_links"]
            self.assertEqual(ml["status"], "audited")
            self.assertEqual(ml["checked_docs"], 4)
            # Only Markdown anchors are counted (helper.py#L1 is not counted as an anchor check)
            self.assertEqual(ml["checked_anchors"], 8)
            self.assertFalse(ml["clean"])
            reasons = {(item["doc"], item["target"], item["reason"]) for item in ml["broken_links"]}
            self.assertEqual(
                reasons,
                {
                    ("GUIDE.md", "#does-not-exist", "missing_anchor"),
                    ("GUIDE.md", "EVIDENCE.md#wrong-heading", "missing_anchor"),
                    ("GUIDE.md", "EVIDENCE.md#fake-tilde-heading", "missing_anchor"),
                    ("config/program/README.md", "../../NO_SUCH_DOC.md", "missing_target"),
                },
            )
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

    def test_non_redistribution_flags_expanded_archive_and_office_extensions(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "docs").mkdir()
            for fname in ("a.7z", "b.doc", "c.gz", "d.ods", "e.ppt", "f.pptx", "g.rar", "h.tar", "i.tgz"):
                (repo / "docs" / fname).write_bytes(b"placeholder")
            (repo / "artifacts").mkdir()
            (repo / "artifacts" / "ignored.tar").write_bytes(b"placeholder")
            (repo / "tmp").mkdir()
            (repo / "tmp" / "ignored.7z").write_bytes(b"placeholder")
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            nr = rep["governance_checks"]["non_redistribution"]
            self.assertFalse(nr["clean"])
            self.assertFalse(rep["artifacts_directory_consulted"])
            self.assertEqual(
                nr["forbidden_files"],
                [f"docs/{n}" for n in ("a.7z", "b.doc", "c.gz", "d.ods", "e.ppt", "f.pptx", "g.rar", "h.tar", "i.tgz")],
            )

    def test_non_redistribution_scans_arbitrary_top_level_dirs_and_skips_caches_and_symlinks(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "studies" / "nested").mkdir(parents=True)
            (repo / "studies" / "nested" / "supplement.zip").write_bytes(b"PK\x03\x04")
            for skipped in ("artifacts", "tmp", ".mypy_cache", ".ruff_cache", "node_modules", ".claude"):
                (repo / skipped).mkdir(exist_ok=True)
                (repo / skipped / "ignored.zip").write_bytes(b"PK\x03\x04")
            outside = Path(tmp) / "outside_dir"
            outside.mkdir()
            (outside / "external.zip").write_bytes(b"PK\x03\x04")
            os.symlink(outside, repo / "linked_studies")
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            nr = rep["governance_checks"]["non_redistribution"]
            self.assertFalse(nr["clean"])
            self.assertEqual(nr["forbidden_files"], ["studies/nested/supplement.zip"])
            self.assertFalse(rep["artifacts_directory_consulted"])
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

    def test_non_redistribution_flags_scientific_and_raw_data_extensions_without_consulting_artifacts(self):
        new_files = (
            "mesh.stl",
            "series.soft",
            "prism.pzfx",
            "reads.fastq",
            "aligned.bam",
            "counts.mtx",
            "anndata.h5ad",
        )
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "docs").mkdir()
            for fname in new_files:
                (repo / "docs" / fname).write_bytes(b"placeholder")
            (repo / "artifacts").mkdir()
            (repo / "artifacts" / "ignored.stl").write_bytes(b"placeholder")
            (repo / "artifacts" / "ignored.h5ad").write_bytes(b"placeholder")
            (repo / "tmp").mkdir()
            (repo / "tmp" / "ignored.fastq").write_bytes(b"placeholder")
            out = Path(tmp) / "out"
            audit_inventory(repo, out)
            rep = json.loads((out / "inventory_audit_report.json").read_bytes())
            nr = rep["governance_checks"]["non_redistribution"]
            self.assertEqual(nr["status"], "audited")
            self.assertEqual(len(nr["forbidden_extensions"]), 22)
            self.assertFalse(nr["clean"])
            self.assertFalse(rep["artifacts_directory_consulted"])
            self.assertEqual(
                nr["forbidden_files"],
                sorted(f"docs/{name}" for name in new_files),
            )
            self._assert_no_host_paths_in_bundle(out, repo, ROOT)

            # Removing docs/ leaks while leaving artifacts/ and tmp/ copies stays clean=True.
            for fname in new_files:
                (repo / "docs" / fname).unlink()
            out_clean = Path(tmp) / "out_clean"
            audit_inventory(repo, out_clean)
            rep_clean = json.loads((out_clean / "inventory_audit_report.json").read_bytes())
            self.assertTrue(rep_clean["governance_checks"]["non_redistribution"]["clean"])
            self.assertFalse(rep_clean["artifacts_directory_consulted"])

    def test_roadmap_structure_enforces_assessment_date_at_least_latest_decision_date(self):
        omit = object()
        cases = (
            ("equal_date_clean", "2026-12-08", "2026-12-08", True, True, ""),
            ("newer_date_clean", "2026-12-09", "2026-12-08", True, True, ""),
            ("stale_date_flagged", "2026-12-07", "2026-12-08", False, False, "precedes latest decision_log date"),
            ("missing_assessment_date_flagged", omit, "2026-12-08", False, False, "missing assessment_date"),
            ("null_assessment_date_flagged", None, "2026-12-08", False, False, "invalid assessment_date"),
            ("compact_iso_assessment_date_flagged", "20261208", "2026-12-08", False, False, "invalid assessment_date"),
            ("malformed_assessment_date_flagged", "2026-02-30", "2026-12-08", False, False, "invalid assessment_date"),
            ("malformed_decision_date_flagged", "2026-12-08", "2026-13-01", False, False, "has invalid date"),
            ("null_decision_date_flagged", "2026-12-08", None, False, False, "has invalid date"),
            ("int_decision_date_flagged", "2026-12-08", 20261208, False, False, "has invalid date"),
            ("bool_decision_date_flagged", "2026-12-08", True, False, False, "has invalid date"),
            ("datetime_decision_date_flagged", "2026-12-08", "2026-12-08T00:00:00", False, False, "has invalid date"),
            ("mixed_missing_decision_date_flagged", "2026-12-08", omit, False, False, "is missing date"),
        )
        for label, assess_date, dec_date, expect_clean, expect_flag, expect_err in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                repo = Path(tmp) / "repo"
                _copy_tracked_evidence_tree(repo)
                (repo / "config" / "program").mkdir(parents=True)
                d28 = {"id": "D28"}
                if dec_date is not omit:
                    d28["date"] = dec_date
                roadmap = {
                    "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
                    "decision_log": [
                        {"id": "D01", "date": "2026-10-11"},
                        d28,
                    ],
                }
                if assess_date is not omit:
                    roadmap["assessment_date"] = assess_date
                (repo / "config" / "program" / "roadmap.json").write_text(
                    json.dumps(roadmap), encoding="utf-8"
                )
                out = Path(tmp) / "out"
                audit_inventory(repo, out)
                rep = json.loads((out / "inventory_audit_report.json").read_bytes())
                self.assertFalse(rep["artifacts_directory_consulted"])
                rs = rep["governance_checks"]["roadmap_structure"]
                self.assertEqual(rs["status"], "audited")
                self.assertEqual(rs["clean"], expect_clean, rs)
                self.assertEqual(rs["assessment_date_gte_max_decision_date"], expect_flag, rs)
                if expect_err:
                    self.assertIn(expect_err, " | ".join(rs["errors"]))
                else:
                    self.assertEqual(rs["errors"], [])
                self._assert_no_host_paths_in_bundle(out, repo, ROOT)

        # Direct _audit_roadmap_structure check on non-list decision_log and non-dict entry:
        # assessment_date_gte_max_decision_date must be False (never True).
        rs_nonlist = _audit_roadmap_structure({
            "assessment_date": "2026-12-08",
            "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
            "decision_log": "invalid",
        })
        self.assertFalse(rs_nonlist["clean"], rs_nonlist)
        self.assertIs(rs_nonlist["assessment_date_gte_max_decision_date"], False, rs_nonlist)
        self.assertIn("section decision_log must be a list", " | ".join(rs_nonlist["errors"]))

        rs_nondict = _audit_roadmap_structure({
            "assessment_date": "2026-12-08",
            "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
            "decision_log": [{"id": "D01", "date": "2026-10-11"}, "bad-entry"],
        })
        self.assertFalse(rs_nondict["clean"], rs_nondict)
        self.assertIs(rs_nondict["assessment_date_gte_max_decision_date"], False, rs_nondict)
        self.assertIn("decision_log[1] must be an object", " | ".join(rs_nondict["errors"]))

        # Full audit_inventory checks for explicit null assessment_date on empty decision_log
        # and fail-closed InputError on non-list decision_log.
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            _copy_tracked_evidence_tree(repo)
            (repo / "config" / "program").mkdir(parents=True)
            (repo / "config" / "program" / "roadmap.json").write_text(
                json.dumps({
                    "assessment_date": None,
                    "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
                    "decision_log": [],
                }),
                encoding="utf-8",
            )
            out_null = Path(tmp) / "out_null"
            audit_inventory(repo, out_null)
            rep = json.loads((out_null / "inventory_audit_report.json").read_bytes())
            rs = rep["governance_checks"]["roadmap_structure"]
            self.assertFalse(rs["clean"], rs)
            self.assertIs(rs["assessment_date_gte_max_decision_date"], False, rs)
            self.assertIn("invalid assessment_date None", " | ".join(rs["errors"]))

            (repo / "config" / "program" / "roadmap.json").write_text(
                json.dumps({
                    "assessment_date": "2026-12-08",
                    "gates": [{"id": "G1", "domain": "planning", "status": "defined"}],
                    "decision_log": "invalid",
                }),
                encoding="utf-8",
            )
            out_bad = Path(tmp) / "out_bad"
            with self.assertRaisesRegex(InputError, "decision_log must be a list"):
                audit_inventory(repo, out_bad)
            self.assertFalse(out_bad.exists())

    def test_jin_2026_and_stemcr_2026_cross_inventory_reconciliation(self):
        addendum = json.loads(
            (ROOT / "config/source_inventories/late_2026_umbilical_and_ap_hardware_addendum.json").read_bytes()
        )
        jin_add = next(c for c in addendum["candidates"] if c.get("pmcid") == "PMC13737210")
        self.assertEqual(jin_add["audit_module"], "src/wombmodels/yolk_sac_source.py")
        self.assertEqual(jin_add["candidate_observation_card"], "config/observations/jin_2026_yolk_sac_candidate.json")
        self.assertEqual(jin_add["source_inventory"], "config/source_inventories/jin_yolk_sac_2026.json")
        self.assertIn("Supplementary Data 5", " ".join(jin_add["key_qualifications"]))
        self.assertIn("Supplementary Data 1-4", " ".join(jin_add["key_qualifications"]))

        jin_inv = json.loads((ROOT / "config/source_inventories/jin_yolk_sac_2026.json").read_bytes())
        self.assertEqual(jin_inv["pmcid"], "PMC13737210")
        self.assertEqual(jin_inv["pmid"], "42443464")
        self.assertEqual(jin_inv["audit_module"], "src/wombmodels/yolk_sac_source.py")
        self.assertEqual(jin_inv["candidate_observation_card"], "config/observations/jin_2026_yolk_sac_candidate.json")

        screen = json.loads((ROOT / "config/source_inventories/recent_literature_screen_2026_12_06.json").read_bytes())
        stemcr = next(c for c in screen["candidates"] if c.get("doi") == "10.1016/j.stemcr.2026.103085")
        self.assertEqual(stemcr["pmcid"], "PMC13681318")
        self.assertEqual(stemcr["pmid"], "42785306")


if __name__ == "__main__":
    unittest.main()
