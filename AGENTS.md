# Project guidance

- Preserve the long-term ambition of complete human ectogenesis from IVF through birth while labeling achieved, reported, announced, prospective and unassessed capabilities separately.
- This repository contains evidence mapping and offline computational fixtures. Do not add donor collection or IVF procedures, embryo-culture instructions, animal surgery/trial protocols, device assembly, physiological setpoints, live hardware controls or clinical recommendations.
- Legacy numerical examples (`T01`–`T35`) are archived artificial dimensionless software fixtures, and `T36` (`ovine_partial_support.py`, D25), `T37` (`ovine_support_extensions.py` plus dimensional `visualize-twin`, D26), `T38` (`ovine_observability.py` plus 4-trace dimensional `visualize-twin`, D27), and `T39` (`ovine_handoff_compatibility.py` plus 4-world dimensional `visualize-twin`, D28) are archived synthetic dimensional Ovis aries partial-support and handoff contracts with declared units and species. Under Decision D29, dimensional biophysical scaling and retrospective empirical model benchmarking are authorized in living subpackages (`src/wombmodels/physics/`, `src/wombmodels/benchmarks/`, `src/wombmodels/engineering/`, with corresponding test subpackages `tests/physics/`, `tests/benchmarks/`, `tests/engineering/` — every living `src/` and `tests/` subpackage directory MUST include an `__init__.py` so recursive receipt hashing, `unittest discover`, and `scripts/fast_tests.py` stay aligned) without adding per-file `roadmap.json` pin-locks, provided every module carries explicit species, developmental-stage, non-clinical, non-setpoint, non-protocol, and nuisance-parameter/partial-identifiability uncertainty provenance metadata and avoids cross-lab parameter fabrication. Dimensional values and retrospective model fits do not imply prospective biological validation, clinical relevance, human prediction, or physiological setpoints; do not silently assign biological units elsewhere or equate runtime with gestational time.
- Keep species, actual developmental intervals, stage coverage, comparators, adverse outcomes and source classes distinct. Never concatenate studies into complete gestation evidence or infer fewer congenital defects from environmental control.
- Complete human gestation, surrogacy replacement and reduced congenital defects remain unassessed/undemonstrated in the initial ledger. Add human-reviewed primary evidence before revising such claims; do not upgrade an announcement, proposed trial or regulator discussion into a measured result.
- Do not produce readiness percentages, biological safety scores or lifetime benefit predictions from software fixtures. Oracle monitoring ground truth is unavailable in real deployment; label that limitation.
- Runtime uses Python standard library only. Inputs must remain bounded and must not select arbitrary code, hardware endpoints or remote control actions.
- Output destinations are exclusive. Publish receipt last, preserve exact inputs, hash source implementation and outputs, and reject malformed/nonfinite values. Do not register synthetic exchange results as biological assays.
- ResearchDesk is an optional loose bridge for normal searches, campaigns and dossiers. Local status discovery may export only ectogenesis blueprint metadata, not private notes/campaigns or credentials; do not submit jobs through it.
- Use the parent workspace `dev` Compose service for compatible test/build commands. Run meaningful tests for numerical limits, conservation, event boundaries, provenance/claim separation and malformed inputs after changes.
- CI sees only tracked files, and `artifacts/` is untracked. Use `PYTHONDONTWRITEBYTECODE=1 python3 -B -W error::ResourceWarning scripts/fast_tests.py` for the `~1-2 min` inner-loop unit, physics, benchmark, and governance-contract suite during iteration, and before committing or pushing run `python scripts/clean_checkout_tests.py`. A test that reads `artifacts/` must carry `requires_local_evidence` (`tests/local_evidence.py`), so a clean clone reports it as skipped. Pinned SHA-256 values and byte sizes must hold on the committed bytes: `.gitattributes` keeps `config/observations`, `config/perfusion_observations` and `config/source_inventories` byte-exact, so hash those files as they are, not after a line-ending change.
- Update `tests/test_program_status.py` pinned structural spot-checks in the same change as any `config/program/roadmap.json` status or dependency edit; eligibility itself is derived, not hardcoded.
- Work in this repository's own Git history. Do not push, publish or commit another repository's changes without the user's task authorization.

## Agent tooling (portable across harnesses)

<!-- agent-toolbox:installed -->

This repo vendors its agent tooling (no secrets inside) so Claude Code,
Cline, Codex, OpenCode, Kilo Code, Kimi Code and Grok share one setup:

- `.mcp.json` — project MCP servers:
  `scholar` (PubMed, OpenAlex, Semantic Scholar, CORE, ORCID, Crossref),
  `web` (Exa, Brave, Jina, Firecrawl), `github` (read-only, token via
  `gh auth token`), `context7` (library docs), `playwright` (browser).
- `opencode.json` — the same servers for OpenCode;
  `AGENT_TOOLS.md` has merge snippets for Codex / Cline / Kilo Code and
  CLI fallbacks for Kimi / Grok.
- `.claude/skills/` — project skills: citation-check, literature-search, web-research, secrets-guard, regen-guardrails, fold-providers.
- Keys: `~/.config/ai-keys.env` via the `agentkeys` loader — never in git,
  MCP config or chat. Run `secrets-guard` (`--staged`) before committing.
