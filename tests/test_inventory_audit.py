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
from wombmodels.inventory_audit import RESULT_KIND, audit_inventory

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
        self.assertEqual(counts["observation_cards_valid"], 34)
        self.assertEqual(counts["total_observations"], 1714)
        self.assertEqual(counts["total_measurement_pairs"], 17)
        self.assertEqual(counts["total_cohort_coverage_records"], 248)
        self.assertGreaterEqual(counts["source_inventory_jsons"], 37)
        self.assertEqual(counts["perfusion_observation_jsons"], 4)
        self.assertEqual(counts["evidence_json_sources"], 5)
        self.assertEqual(counts["evidence_json_claims"], 8)
        self.assertEqual(counts["evidence_json_human_transitions"], 5)
        self.assertTrue(self.report["evidence_ledger_summary"]["all_human_transitions_not_reported"])
        self.assertFalse(self.report["biological_validation_claim"])
        self.assertFalse(self.report["evidence_md_modified"])
        self.assertFalse(self.report["artifacts_directory_consulted"])
        self.assertEqual(self.report["scientific_review"], "not_established_by_this_tool")

        with (self.out / "observation_cards_summary.csv").open(encoding="utf-8", newline="") as fh:
            obs_csv = list(csv.DictReader(fh))
        self.assertEqual(len(obs_csv), 34)
        with (self.out / "source_inventories_summary.csv").open(encoding="utf-8", newline="") as fh:
            inv_csv = list(csv.DictReader(fh))
        self.assertEqual(len(inv_csv), counts["source_inventory_jsons"])

    def test_detects_preexisting_evidence_md_orphaned_table_rows_read_only(self):
        hygiene = self.report["evidence_ledger_summary"]["evidence_md_table_hygiene"]
        self.assertEqual(hygiene["primary_table_start_line"], 5)
        self.assertEqual(hygiene["primary_table_end_line"], 32)
        self.assertEqual(hygiene["orphaned_pipe_row_count"], 2)
        self.assertEqual([r["line"] for r in hygiene["orphaned_pipe_rows"]], [71, 72])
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
        self.assertGreaterEqual(roadmap["tracked_pins_checked"], 89)
        self.assertEqual(roadmap["tracked_pins_matched"], roadmap["tracked_pins_checked"])
        self.assertTrue(roadmap["all_tracked_match"])
        self.assertEqual(roadmap["tracked_pin_mismatches"], [])
        self.assertGreaterEqual(roadmap["untracked_artifact_pins_skipped"], 9)
        self.assertEqual(roadmap["biological_clinical_gates_checked"], 6)
        self.assertEqual(roadmap["biological_gates_advanced"], 0)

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
        self.assertGreater(refs["checked_refs"], 0)

        non_redist = gov["non_redistribution"]
        self.assertEqual(non_redist["status"], "audited")
        self.assertTrue(non_redist["clean"], non_redist)
        self.assertEqual(non_redist["forbidden_files"], [])
        self.assertGreater(non_redist["scanned_files"], 0)

        md_links = gov["markdown_links"]
        self.assertEqual(md_links["status"], "audited")
        self.assertTrue(md_links["clean"], md_links)
        self.assertEqual(md_links["broken_links"], [])
        self.assertGreater(md_links["checked_docs"], 0)
        self.assertGreater(md_links["checked_links"], 0)

        cli_parity = gov["cli_readme_parity"]
        self.assertEqual(cli_parity["status"], "audited")
        self.assertTrue(cli_parity["clean"], cli_parity)
        self.assertEqual(cli_parity["missing_from_readme"], [])
        self.assertEqual(cli_parity["extra_in_readme"], [])
        self.assertGreaterEqual(cli_parity["cli_command_count"], 67)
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


if __name__ == "__main__":
    unittest.main()
