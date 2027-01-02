# Public Dataset & Preprint Status Re-Check (`2027-01-02`, Pre-`2027-01-09` Audit)

**Date checked:** `2027-01-02` (7 days ahead of the `2027-01-09` ninety-day audit checklist item 5 in [AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md](../../AGENT_PRE_AUDIT_DOSSIER_R17_R22_2026-12-13.md))
**Authoring class:** AI-assisted, agent-run read-only metadata verification for a personal hobby and learning project (**not** independent external specialist review).
**Strict guardrails:** `no_author_contact = true` (zero outreach to any author, curator, or journal), zero raw article/supplement/FASTQ downloads, zero edits to [EVIDENCE.md](../../EVIDENCE.md) or `config/source_inventories/*.json`, `biological_gates_advanced: 0`, `clinical_setpoints: false`, `procurement_authorized: false`, `protocol_instruction: false`.

---

## 1. Summary Table (`2027-01-02` Live Read-Only Public API Check vs. `2026-12-06` Baseline)

| Target Record | Tracked Local Provenance | Prior Baseline (`2026-12-06`) | Live Read-Only Check (`2027-01-02`, HTTP 200 APIs) | Status Delta & Advisory `2027-01-09` Action |
| --- | --- | --- | --- | --- |
| **`GSE263528` / `PRJNA1097989`** → Bi et al. (*Nat Cell Biol*, `10.1038/s41556-026-02106-4`, PMID `42946776`) | [gse263528_bi_2026_linkage_update.json](../../config/source_inventories/gse263528_bi_2026_linkage_update.json), [gse263528_human_embryo_endometrial_assembloid.json](../../config/source_inventories/gse263528_human_embryo_endometrial_assembloid.json) | GEO `last_update_date: Aug 22 2026`, no `!Series_pubmed_id`; SRA `PRJNA1097989` `esearch = 0`; `SRX24196546` & `SRX33425832` suppressed; Bi et al. paywalled (`isOpenAccess: N`). | **GEO:** `!Series_status = Public on Aug 21 2026`, `!Series_last_update_date = Aug 22 2026`, still no `!Series_pubmed_id`. **SRA `esearch`:** `count = 0` (`No items found`). **SRA `efetch`:** `SRX24196546` and `SRX33425832` both return `SRA Experiment ... is not public`. **Europe PMC:** `Nat Cell Biol 28(11):2382-2395 (2026)`, `isOpenAccess: "N"`, `inEPMC: "N"`, `inPMC: "N"`, `hasSuppl: "N"`, `citedByCount: 1`. | **No change.** Keep `EVIDENCE.md` line 15 at owner-enriched status with SRA non-public and paywalled embryo denominators unreviewed. |
| **Lokshtanov et al. (2026)** (`10.64898/2026.03.17.710314`, bioRxiv v1, `PPR1217583`) | [lokshtanov_2026_terminal_candidate.json](../../config/observations/lokshtanov_2026_terminal_candidate.json) | bioRxiv v1 (`2026-03-18`, `CC BY 4.0`); no peer-reviewed journal match; no separate Figure 4D unit table found. | **bioRxiv `/pubs/`:** `no articles found for published version` (`collection: []`). **bioRxiv `/details/`:** `count = 1`, only `version = 1` (`date = 2026-03-18`, `published = "NA"`, `license = "cc_by"`). **Europe PMC:** `hitCount = 1`, preprint `PPR1217583` (`source: "PPR"`) only. | **No change.** Confirm **Held** out of `EVIDENCE.md` as `unreviewed_preprint` (`R-21` / Wave G `3.1B` separated comparator only). |
| **Gurhan, Yilmaz, Lokshtanov et al. (2026)** (`10.64898/2026.11.17.767265`, bioRxiv v1 `PRI-ExUt`, `PPR1372205`) | [LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md](../../LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md), [OWNER_REVIEW_LOG_2026-12-08.md](../../OWNER_REVIEW_LOG_2026-12-08.md) | bioRxiv v1 (`2026-11-19`, `cc_by_nd`); owner-held out of `EVIDENCE.md` pending peer review. | **bioRxiv `/pubs/`:** `no articles found for published version` (`collection: []`). **bioRxiv `/details/`:** `count = 1`, only `version = 1` (`date = 2026-11-19`, `published = "NA"`, `license = "cc_by_nd"`). **Europe PMC:** `hitCount = 1`, preprint `PPR1372205` (`source: "PPR"`, `isOpenAccess: "N"`) only. | **No change.** Keep **Held** out of `EVIDENCE.md` pending peer-reviewed journal publication. |
| **Tan, Yao, Sun et al. (2026)** (`10.64898/2026.11.20.767777`, bioRxiv v1, `PPR1378051`) | [LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md](../../LATE_2026_PREPRINT_AND_GSE263528_REVIEW_PACKET_2026-12-06.md), [OWNER_REVIEW_LOG_2026-12-08.md](../../OWNER_REVIEW_LOG_2026-12-08.md) | bioRxiv v1 (`2026-11-25`, `cc_by_nc_nd`); full text HTTP 403; owner-held out of `EVIDENCE.md` pending peer review. | **bioRxiv `/pubs/`:** `no articles found for published version` (`collection: []`). **bioRxiv `/details/`:** `count = 1`, only `version = 1` (`date = 2026-11-25`, `published = "NA"`, `license = "cc_by_nc_nd"`). **Europe PMC:** `hitCount = 1`, preprint `PPR1378051` (`source: "PPR"`, `isOpenAccess: "N"`) only. | **No change.** Keep **Held** out of `EVIDENCE.md` pending peer-reviewed journal publication. |

---

## 2. Exact Read-Only Endpoints Queried (`2027-01-02`)

All queries were strictly read-only metadata lookups against official public index APIs (zero authenticated scraping, zero full-text downloads, zero contact with authors):

1. NCBI GEO Series text metadata: `https://www.ncbi.nlm.nih.gov/geo/query/acc.cgi?acc=GSE263528&targ=self&form=text&view=quick` (`HTTP 200`)
2. NCBI E-utilities SRA `esearch` (`PRJNA1097989`) and `efetch` (`SRX24196546`, `SRX33425832`): `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/` (`HTTP 200`)
3. Europe PMC REST `search` (`format=json`) for DOI `10.1038/s41556-026-02106-4` and exact DOI/title queries for `Lokshtanov 2026`, `Gurhan 2026`, and `Tan/Yao/Sun 2026` (`HTTP 200`)
4. bioRxiv Content API `/pubs/biorxiv/<doi>` and `/details/biorxiv/<doi>` for all three preprints (`HTTP 200`)

---

## 3. Scope Boundaries & Re-Open Rule

- **Bounded index snapshot:** These API results verify public status in NCBI GEO/SRA, Europe PMC, and the bioRxiv API on `2027-01-02`; they do not prove that private, institutional, or newly accepted (not yet indexed) journal versions or unit-linked datasets do not exist elsewhere.
- **Stop-filter compliance (`PROGRAM_PLAN.md`):** Because none of the four records changed status between `2026-12-06` and `2027-01-02`, do **not** run repeated automated data searches on these four records until an explicit external trigger (new DOI, journal publication alert, or owner-directed post-`2027-01-09` review cycle).
- **Governance status:** `T05` (`held`), `T06` (`waiting_dependency`), `T09` (`waiting_dependency`), and all gates `G1`–`G8` (`biological_gates_advanced: 0`) remain unchanged. See [OWNER_DECISION_BALLOT_2027-01-09.md](OWNER_DECISION_BALLOT_2027-01-09.md) for the owner's `2027-01-09` confirmation checkbox.
