"""Pure-stdlib verification tests for docs/pre_audit_2027_01_09/ pre-audit ballot & T06 briefs.

Verifies:
1. Exact presence, UTF-8/LF hygiene, zero trailing whitespace, and concise packet bounds.
2. Zero host-path leakage via tests/host_path_helpers.assert_no_host_path_leak (with real bytes + *paths).
3. Non-clinical, unsent, no-author-contact, hobby/AI-assisted, and zero-gate-advancement guardrails.
4. Relative Markdown link resolution inside the repository and live cross-check of Explorer
   `#studio=...&preset=...` deep-links against docs/explorer/js/app.js, studio*.js, and explorer_data.json.
5. Quantitative consistency spot-checks against tracked explorer_data.json and Wave F/G JSON summaries.
"""
from __future__ import annotations

import ast
import json
import re
import sys
import unittest
from pathlib import Path
from urllib.parse import parse_qs

ROOT = Path(__file__).resolve().parents[1]
PRE_AUDIT_DIR = ROOT / "docs" / "pre_audit_2027_01_09"
EXPLORER_DIR = ROOT / "docs" / "explorer"
EXPLORER_DATA_PATH = EXPLORER_DIR / "data" / "explorer_data.json"
WAVE_F_PARETO_PATH = ROOT / "config" / "colab_studies" / "wave_f_2026_12_29" / "study_3_4_pareto_summary.json"
WAVE_F_NUTS_PATH = ROOT / "config" / "colab_studies" / "wave_f_2026_12_29" / "study_3_2_nuts_identifiability_summary.json"
WAVE_G_DIFF_PATH = ROOT / "config" / "colab_studies" / "wave_g_2026_12_29" / "study_3_1_3d_diffusion_summary.json"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.host_path_helpers import assert_no_host_path_leak

EXPECTED_DOCS = (
    "OWNER_DECISION_BALLOT_2027-01-09.md",
    "T06_BRIEF_1_EMBRYOLOGY_DIFFUSION.md",
    "T06_BRIEF_2_PLACENTA_METABOLISM.md",
    "T06_BRIEF_3_AP_OXYGENATOR_HYDRAULICS.md",
    "T06_BRIEF_4_CONTROLS_OBSERVABILITY_BENCH.md",
    "DATASET_STATUS_RECHECK_2027-01-02.md",
)

BRIEF_REQUIRED_STUDIO = {
    "T06_BRIEF_1_EMBRYOLOGY_DIFFUSION.md": "diffusion",
    "T06_BRIEF_2_PLACENTA_METABOLISM.md": "metabolism",
    "T06_BRIEF_3_AP_OXYGENATOR_HYDRAULICS.md": "oxygenator",
    "T06_BRIEF_4_CONTROLS_OBSERVABILITY_BENCH.md": "ovine",
}

MD_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
FENCED_BLOCK_RE = re.compile(r"```.*?```", re.DOTALL)
INLINE_CODE_RE = re.compile(r"`[^`]*`")
STUDIO_KEY_RE = re.compile(r"^\s*([a-z0-9_]+)\s*:\s*\{\s*mountId:", re.MULTILINE)
JS_ID_RE = re.compile(r'\bid:\s*"([a-zA-Z0-9_-]+)"')


def _strip_code(text: str) -> str:
    return INLINE_CODE_RE.sub("", FENCED_BLOCK_RE.sub("", text))


def _heading_slugs(text: str) -> set[str]:
    slugs: set[str] = set()
    for line in FENCED_BLOCK_RE.sub("", text).splitlines():
        m = re.match(r"^#{1,6}\s+(.*)$", line)
        if not m:
            continue
        raw = m.group(1).strip().lower()
        raw = re.sub(r"[`*_~]", "", raw)
        raw = re.sub(r"[^a-z0-9\s-]", "", raw)
        slug = re.sub(r"\s+", "-", raw).strip("-")
        if slug:
            slugs.add(slug)
    return slugs


def _valid_explorer_contract() -> tuple[set[str], dict[str, set[str]]]:
    app_js = (EXPLORER_DIR / "js" / "app.js").read_text(encoding="utf-8")
    studios = set(STUDIO_KEY_RE.findall(app_js))
    data = json.loads(EXPLORER_DATA_PATH.read_text(encoding="utf-8"))

    studio_js_map = {
        "evidence": EXPLORER_DIR / "js" / "studios" / "studio1_evidence.js",
        "diffusion": EXPLORER_DIR / "js" / "studios" / "studio2_diffusion.js",
        "metabolism": EXPLORER_DIR / "js" / "studios" / "studio3_metabolism.js",
        "oxygenator": EXPLORER_DIR / "js" / "studios" / "studio4_oxygenator.js",
        "ovine": EXPLORER_DIR / "js" / "studios" / "studio5_ovine.js",
        "trajectories": EXPLORER_DIR / "js" / "studios" / "studio6_trajectories.js",
    }
    valid_presets: dict[str, set[str]] = {s: set() for s in studios}
    for s_key, path in studio_js_map.items():
        if s_key in valid_presets and path.is_file():
            valid_presets[s_key].update(JS_ID_RE.findall(path.read_text(encoding="utf-8")))

    valid_presets["diffusion"].update(
        p["id"] for p in data["studio_2_diffusion_niche"]["niche_mechanics"]["interactive_presets"]
    )
    valid_presets["diffusion"].update(
        r["regime_id"] for r in data["studio_2_diffusion_niche"]["reaction_diffusion_regimes"]
    )
    valid_presets["metabolism"].update(
        p["id"] for p in data["studio_3_metabolism_placenta"]["tca_presets"]
    )
    valid_presets["oxygenator"].update(
        p["id"] for p in data["studio_4_ap_oxygenator"]["design_presets"]
    )
    valid_presets["trajectories"].update(
        b["id"] for b in data["studio_6_trajectory_3d"]["dimensional_bundles"]
    )
    valid_presets["trajectories"].update(
        b["id"] for b in data["studio_6_trajectory_3d"]["dimensionless_bundles"]
    )
    return studios, valid_presets


class TestPreAudit20270109Docs(unittest.TestCase):
    def test_pure_stdlib_test_module(self) -> None:
        tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
        stdlib = set(sys.stdlib_module_names)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    self.assertIn(root_mod, stdlib | {"tests"}, f"Unexpected import: {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                self.assertIn(root_mod, stdlib | {"tests"}, f"Unexpected import: {node.module}")

    def test_expected_files_exist_and_hygiene(self) -> None:
        self.assertTrue(PRE_AUDIT_DIR.is_dir(), f"Missing directory: {PRE_AUDIT_DIR}")
        actual = sorted(p.name for p in PRE_AUDIT_DIR.iterdir())
        self.assertEqual(actual, sorted(EXPECTED_DOCS))

        for name in EXPECTED_DOCS:
            path = PRE_AUDIT_DIR / name
            self.assertFalse(path.is_symlink(), f"Symlink forbidden: {name}")
            raw = path.read_bytes()
            self.assertGreater(len(raw), 500, f"Document unexpectedly short: {name}")
            self.assertLess(len(raw), 15_000, f"Document should stay concise (<15 KB): {name}")
            self.assertNotIn(b"\r\n", raw, f"CRLF forbidden in {name}")
            self.assertTrue(raw.endswith(b"\n"), f"Missing trailing newline in {name}")
            text = raw.decode("utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                self.assertEqual(
                    line,
                    line.rstrip(" \t"),
                    f"Trailing whitespace in {name}:{lineno}",
                )

    def test_no_host_path_leaks_and_negative_guard(self) -> None:
        check_paths = (ROOT, Path.home(), Path.cwd(), PRE_AUDIT_DIR)
        for name in EXPECTED_DOCS:
            doc_path = PRE_AUDIT_DIR / name
            raw = doc_path.read_bytes()
            assert_no_host_path_leak(self, raw, *check_paths, doc_path, label=name)

        synthetic_leak = f"leaked path: {ROOT.as_posix()}/docs".encode("utf-8")
        with self.assertRaises(AssertionError):
            assert_no_host_path_leak(self, synthetic_leak, ROOT, label="negative_probe")

    def test_mandatory_guardrails_and_framing(self) -> None:
        for name in EXPECTED_DOCS:
            text = (PRE_AUDIT_DIR / name).read_text(encoding="utf-8")
            lower = text.lower()
            self.assertIn("personal hobby and learning", lower, f"Missing hobby framing in {name}")
            self.assertIn("ai", lower, f"Missing AI-assisted visibility in {name}")
            self.assertIn("agent-run", lower, f"Missing agent-run distinction in {name}")
            self.assertIn("no_author_contact = true", text, f"Missing no_author_contact in {name}")
            self.assertIn("biological_gates_advanced: 0", text, f"Missing gate invariant in {name}")
            self.assertIn("clinical_setpoints: false", text, f"Missing non-clinical flag in {name}")
            self.assertIn("procurement_authorized: false", text, f"Missing procurement flag in {name}")
            self.assertIn("protocol_instruction: false", text, f"Missing protocol flag in {name}")

        for brief_name in BRIEF_REQUIRED_STUDIO:
            text = (PRE_AUDIT_DIR / brief_name).read_text(encoding="utf-8")
            self.assertIn("UNSENT", text, f"Missing UNSENT marker in {brief_name}")
            self.assertIn("accept / revise / insufficient", text, f"Missing rubric prompt in {brief_name}")
            self.assertIn("cross_species_pooling: false", text, f"Missing species guard in {brief_name}")

        ballot = (PRE_AUDIT_DIR / "OWNER_DECISION_BALLOT_2027-01-09.md").read_text(encoding="utf-8")
        for token in ("R-17", "R-18", "R-27", "R-28", "Wave I", "EVIDENCE.md", "T05", "T06", "U06", "U09", "U13", "GitHub Pages", "PR #15", "PR #16"):
            self.assertIn(token, ballot, f"Ballot missing required decision token: {token}")

        recheck = (PRE_AUDIT_DIR / "DATASET_STATUS_RECHECK_2027-01-02.md").read_text(encoding="utf-8")
        for token in ("GSE263528", "PRJNA1097989", "Lokshtanov", "Gurhan", "Tan, Yao, Sun", "10.64898/2026.03.17.710314", "10.64898/2026.11.17.767265", "10.64898/2026.11.20.767777"):
            self.assertIn(token, recheck, f"Dataset recheck missing required record: {token}")

    def test_relative_markdown_links_and_explorer_deeplinks(self) -> None:
        valid_studios, valid_presets = _valid_explorer_contract()
        resolved_root = ROOT.resolve()

        for name in EXPECTED_DOCS:
            doc_path = PRE_AUDIT_DIR / name
            text = doc_path.read_text(encoding="utf-8")
            stripped = _strip_code(text)
            explorer_studios_found: set[str] = set()

            for match in MD_LINK_RE.finditer(stripped):
                raw_target = match.group(1).strip()
                if raw_target.startswith(("http://", "https://", "mailto:")):
                    continue
                target_file, _, fragment = raw_target.partition("#")
                self.assertFalse(Path(target_file).is_absolute(), f"Absolute link in {name}: {raw_target}")

                resolved = (doc_path.parent / target_file).resolve()
                resolved.relative_to(resolved_root)
                self.assertTrue(resolved.exists(), f"Broken relative link in {name}: {raw_target}")
                self.assertFalse((doc_path.parent / target_file).is_symlink(), f"Symlink target in {name}: {raw_target}")

                if resolved == (EXPLORER_DIR / "index.html").resolve():
                    self.assertTrue(fragment, f"Explorer link missing #studio=... hash in {name}: {raw_target}")
                    params = parse_qs(fragment, keep_blank_values=True)
                    self.assertIn("studio", params, f"Explorer hash missing studio= in {name}: {raw_target}")
                    studio = params["studio"][0]
                    self.assertIn(studio, valid_studios, f"Unknown Explorer studio '{studio}' in {name}")
                    explorer_studios_found.add(studio)
                    if "preset" in params:
                        preset = params["preset"][0]
                        self.assertIn(
                            preset,
                            valid_presets[studio],
                            f"Unknown Explorer preset '{preset}' for studio '{studio}' in {name}",
                        )
                elif fragment and resolved.suffix.lower() == ".md":
                    slugs = _heading_slugs(resolved.read_text(encoding="utf-8"))
                    self.assertIn(fragment.lower(), slugs, f"Missing anchor #{fragment} in {target_file} from {name}")

            if name in BRIEF_REQUIRED_STUDIO:
                req_studio = BRIEF_REQUIRED_STUDIO[name]
                self.assertIn(
                    req_studio,
                    explorer_studios_found,
                    f"{name} must link to Explorer studio '{req_studio}'",
                )

    def test_quantitative_consistency_against_tracked_summaries(self) -> None:
        exp_data = json.loads(EXPLORER_DATA_PATH.read_text(encoding="utf-8"))
        wave_f_pareto = json.loads(WAVE_F_PARETO_PATH.read_text(encoding="utf-8"))
        wave_f_nuts = json.loads(WAVE_F_NUTS_PATH.read_text(encoding="utf-8"))
        wave_g = json.loads(WAVE_G_DIFF_PATH.read_text(encoding="utf-8"))

        b1 = (PRE_AUDIT_DIR / "T06_BRIEF_1_EMBRYOLOGY_DIFFUSION.md").read_text(encoding="utf-8")
        self.assertEqual(wave_g["compute_provenance"]["total_3d_coupled_solves_checked"], 1105)
        self.assertIn("1,105", b1)
        self.assertLess(wave_g["max_global_carbon_rel_residual"], 1e-12)
        self.assertAlmostEqual(wave_g["max_global_carbon_rel_residual"], 3.31e-15, delta=1e-16)
        self.assertIn("3.31e-15", b1)
        self.assertIn("335.2 um", b1)
        self.assertIn("122.0 um", b1)

        b2 = (PRE_AUDIT_DIR / "T06_BRIEF_2_PLACENTA_METABOLISM.md").read_text(encoding="utf-8")
        ashley = exp_data["studio_3_metabolism_placenta"]["placental_transport"]["mass_balance_ashley"]["cohort_summary"]
        self.assertAlmostEqual(ashley["naive_overestimation_factor_min"], 3.88, places=2)
        self.assertAlmostEqual(ashley["naive_overestimation_factor_max"], 32.51, places=2)
        self.assertIn("3.88×–32.51×", b2)
        t4 = exp_data["studio_3_metabolism_placenta"]["identifiability_theorems"]["theorems"][
            "T4_spectral_conditioning_and_profile_bounds"
        ]["full_panel_cit_glu_suc_mal"]
        self.assertAlmostEqual(t4["condition_number_jtj"], 47.93, places=2)
        self.assertIn("47.93", b2)

        b3 = (PRE_AUDIT_DIR / "T06_BRIEF_3_AP_OXYGENATOR_HYDRAULICS.md").read_text(encoding="utf-8")
        scaling = exp_data["studio_4_ap_oxygenator"]["scaling_wall"]
        self.assertAlmostEqual(scaling["fixed_length_resistance_amplification_d_minus_4"], 11.48, places=2)
        self.assertIn("11.48×", b3)
        c24_vaa = wave_f_pareto["study_3_4a_module_3a_pareto"]["cohorts"]["24wk_VAA"]["exploratory_envelopes"]["E1_relaxed"]
        c24_va = wave_f_pareto["study_3_4a_module_3a_pareto"]["cohorts"]["24wk_VA"]["exploratory_envelopes"]["E1_relaxed"]
        self.assertEqual(c24_vaa["periviable_cannula_le_0p90mm_n_feasible"], 278)
        self.assertEqual(c24_vaa["periviable_cannula_le_0p90mm_n_total"], 7814)
        self.assertEqual(c24_va["periviable_cannula_le_0p90mm_n_feasible"], 0)
        self.assertEqual(c24_va["periviable_cannula_le_0p90mm_n_total"], 7813)
        self.assertIn("278 / 7,814", b3)
        self.assertIn("0 / 7,813", b3)

        b4 = (PRE_AUDIT_DIR / "T06_BRIEF_4_CONTROLS_OBSERVABILITY_BENCH.md").read_text(encoding="utf-8")
        fim_full = exp_data["studio_5_ovine_control"]["fim_4_regime"]["regimes"]["full_combined"]
        self.assertAlmostEqual(fim_full["condition_number"], 1292.15, places=2)
        self.assertIn("1292.15", b4)
        rt = wave_f_nuts["key_comparisons"]["bulk_only_ridge_twins"]
        self.assertAlmostEqual(rt["abs_bulk_only_log_likelihood_diff"], 0.719, places=3)
        self.assertAlmostEqual(rt["abs_full_combined_log_likelihood_diff"], 5225.1, places=1)
        self.assertIn("0.719 nats", b4)
        self.assertIn("5,225.1 nats", b4)
        self.assertIn("3.69×", b4)


if __name__ == "__main__":
    unittest.main()
