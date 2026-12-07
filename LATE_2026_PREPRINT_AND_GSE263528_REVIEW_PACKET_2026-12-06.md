# Human-review packet: `GSE263528` → Bi et al. (2026) linkage and November 2026 continuous mouse *ex utero* preprints

**Prepared on:** 2026-12-06
**Review status:** AI-assisted candidate review packet; **human source review pending**. [EVIDENCE.md](EVIDENCE.md) is **unchanged** pending explicit owner review. No author was contacted; no biological, clinical, or regulatory gate advances. No embryo-culture recipes, media formulations, or experimental protocols are recorded here.

---

## Part 1: Resolved publication linkage for `GSE263528` (`PRJNA1097989`)

### Provenance match

On 2026-10-11, [GSE263528_HUMAN_BLASTOID_ENDOMETRIAL_ASSEMBLOID_METADATA_SCREEN_2026-10-11.md](GSE263528_HUMAN_BLASTOID_ENDOMETRIAL_ASSEMBLOID_METADATA_SCREEN_2026-10-11.md) and [EVIDENCE.md](EVIDENCE.md) recorded `GSE263528` (made public on NCBI GEO on 2026-08-21) as an unlinked repository candidate, resolving the `Zhang X` initials collision (`Xinbao Zhang` on GEO vs `Xinwen Zhang` on Song et al. 2026) and leaving article linkage open.

Two weeks later, on **2026-10-27**, **Bi et al.** published [A three-dimensional human co-culture system reveals reciprocal embryo–endometrial adaptation at implantation onset](https://doi.org/10.1038/s41556-026-02106-4) (*Nature Cell Biology*, Nov 2026, PMID `42946776`). Side-by-side live checks on 2026-12-06 establish the match:

| Field | NCBI GEO `GSE263528` (live check 2026-12-06) | Bi et al., *Nature Cell Biology* (`PMID 42946776`, 2026-10-27) |
| --- | --- | --- |
| Title framing | `Reciprocal Embryo-Endometrial adaptation at Implantation Onset Revealed by 3D Human Blastoid/Blastocyst-Endometrial Assembloid Co-Culture` | `A three-dimensional human co-culture system reveals reciprocal embryo-endometrial adaptation at implantation onset` |
| Contributors / authors | `Zhifen Tu`, `Yan Bi`, `Xinbao Zhang`, `Yixuan Wang`, `Jindian Hu`, `Che Chen` | `Bi Y`, `Tu Z`, `Zhang X`, `Hu J`, `Chen C`, ..., `Wang Y` |
| Key biological summary (verbatim match) | `SDC1+MMP7+` co-culture-induced trophoblast subsets in decidualized stromal co-culture, linked to stromal-derived `CSF3` signaling; reciprocal enhanced decidualization and glandular hypersecretory transition | Verbatim abstract match in Europe PMC / PubMed (`SDC1+MMP7+`, stromal `CSF3` signaling, enhanced decidualization, glandular hypersecretory transition) |
| NCBI GEO / SRA status on 2026-12-06 | `last_update_date: Aug 22 2026`; no `!Series_pubmed_id` added yet; NCBI SRA `PRJNA1097989` `esearch` count remains `0`, and inspected SRX records (`SRX24196546`, `SRX33425832`) still report `status="suppressed"` with empty run lists | Paywalled (`isOpenAccess: N` in Europe PMC); publisher full text and sample-to-embryo denominator tables not yet reviewed |

An additive, non-mutating linkage manifest has been written to [config/source_inventories/gse263528_bi_2026_linkage_update.json](config/source_inventories/gse263528_bi_2026_linkage_update.json), leaving the pinned 2026-10-11 [gse263528_human_embryo_endometrial_assembloid.json](config/source_inventories/gse263528_human_embryo_endometrial_assembloid.json) untouched.

### Limits & proposed `EVIDENCE.md` update (pending human review)

- The article covers human blastoids and natural blastocysts in 3D endometrial-assembloid co-culture at **implantation onset only** — not vascularized placental exchange, post-day-14 continuity, or gestation.
- Because the publisher full text is paywalled, embryo counts, exclusions, and the mapping from the 11 GEO GSM matrices (`day2`/`day4`/`EnAo_H0/H2/H6`) to individual embryos remain unverified.
- **Proposed owner-review edit to `EVIDENCE.md` (not yet applied):** Link the existing `GSE263528` row to [Bi et al. (*Nat Cell Biol*, 2026-10-27)](https://doi.org/10.1038/s41556-026-02106-4) (PMID 42946776), noting that this confirms the `Xinbao Zhang` vs `Xinwen Zhang` separation from Song et al. while keeping SRA runs suppressed and full-text embryo denominators unreviewed.

---

## Part 2: Bounded attrition and failure-mode screen of November 2026 continuous mouse *ex utero* preprints

Two independent unreviewed bioRxiv v1 preprints posted six days apart report continuous *ex utero* culture of natural mouse embryos from the zygote stage across the peri-implantation boundary into early organogenesis / E9.5. Neither preprint is peer-reviewed; both carry no-derivatives licenses (`cc_by_nd` and `cc_by_nc_nd`), direct bioRxiv XML routes returned `HTTP 403`, and Europe PMC marks both `inEPMC: N` / `fullTextXML: HTTP 500`. Exa's indexed full-text HTML exposed results text for Gurhan et al. (60,273 chars), while Tan et al. exposed abstract-level text only (2,139 chars). No raw preprint XML or PDF is stored in version control.

### 1. [Gurhan, Yilmaz, Lokshtanov et al. (2026-11-19)](https://doi.org/10.64898/2026.11.17.767265) — PRI-ExUt (`PPR1372205`, bioRxiv v1, `cc_by_nd`)

- **Model & interval:** Natural mouse embryos (`Mus musculus`) cultured continuously from zygote through blastocyst, egg cylinder, gastrulation, neurulation, somitogenesis, axial turning, and neural tube closure up to **E9.5** (16–24 somites), without maternal uterine tissue, exogenous ECM embedding, or endometrial organoid co-culture. Also tests primitive-endoderm-complemented mouse blastoids reaching mid-gastrulation egg-cylinder stages.
- **Reported timing lag & developmental ceiling:**
  - E4.5 blastocysts undergo a **3-day peri-implantation delay** before reaching the E5.5 egg-cylinder stage (culture Day 9 ≈ E6.5, Day 11 ≈ E8.25–E8.5, Day 12 ≈ E9.5).
  - **Ceiling:** A small fraction reach E9.5; **none progressed beyond E9.5** (`none progressed further`).
- **Reported stage-by-stage efficiencies (distinguishing absolute vs conditional denominators):**
  - **Starting cohort → Day 9 (~E6.5):** **~12%** of cultured embryos show proper egg-cylinder growth and elongation.
  - **Conditional effective efficiency among properly developed E6.5 egg cylinders:** **57.3%** reach E7.5, **29.6%** reach E8.5, and **4.9%** reach E8.75–E9.5.
  - **Conditional efficiency among selected E8.5 embryos transferred to roller culture:** **19.3%** reach E9.5 (orbital-shaker controls fail to turn and do not advance past E8.5).
  - **Implied cumulative yield:** Multiplying the reported ~12% E6.5 stage yield by the 4.9% E6.5→E8.75–E9.5 conditional yield indicates **< 1% (~0.6%)** overall progression from starting pre-implantation embryos to E8.75–E9.5; exact batch-level starting zygote/E4.5 denominators sit in Extended Data figures not yet audited.
- **Reported extraembryonic & morphogenetic failure pathology (directly relevant to G1/G2 & T34):**
  - **Aberrant Ectoplacental Cone (EPC) wrapping:** In **57.1%** of analyzed PRI-ExUt embryos (and **100%** of stem-cell TF-SEM/SEMs), where the EPC neither implants into nor invades maternal uterine tissue, primitive-endoderm-derived visceral endoderm aberrantly covers the EPC and surrounds the entire embryo right after the implantation-equivalent stage.
  - **Neural-tube buckling at E8.5 (`n = 20` per condition):** Undulating/buckled neural-tube morphology recurs in PRI-ExUt embryos and SEMs, whereas stage-matched PSI-ExUt embryos (dissected after natural *in utero* implantation and grown in the same roller culture) do not exhibit this defect — ruling out roller shear alone and pointing to missing peri-implantation mechanical/extraembryonic organization.
  - **Trophoblast maturation gap:** Trophoblast giant cell (TGC) progenitors are retained at E9.5, whereas **more differentiated TGC cell types detected *in utero* are reduced or absent** in PRI-ExUt embryos.

### 2. [Tan, Yao, Sun et al. (2026-11-25)](https://doi.org/10.64898/2026.11.20.767777) — Continuous zygote-to-early-organogenesis (`PPR1378051`, bioRxiv v1, `cc_by_nc_nd`)

- **Model & interval:** Natural mouse zygotes cultured continuously through peri-implantation, gastrulation, and into early organogenesis *ex utero* via BMP inhibition and stage-specific metabolic optimization.
- **Bounded access & explicit caveats:** Only abstract-level text was accessible via Europe PMC / Exa on 2026-12-06 (direct bioRxiv XML returned `HTTP 403`; Europe PMC `inEPMC: N`). Starting zygote denominators, stage-specific survival curves, and final developmental stage (E8.5 vs E9.5) remain unverified.
- **Adverse / limit findings stated in the abstract:** Cultured embryos explicitly **retain developmental delays and molecular differences from *in vivo* embryos** — independent confirmation from a second laboratory that bridging implantation without maternal-interface interactions leaves residual timing and molecular divergence.

---

## Program implications & proposed `EVIDENCE.md` draft rows (pending human review)

- **Why these two preprints matter for G1 / G2:** They show in mouse that continuous zygote-to-E9.5 progression does not strictly require live uterine tissue, **yet** the Gurhan et al. pathology (sub-1% cumulative yield, 3-day lag, 57.1% aberrant visceral-endoderm EPC wrapping, missing differentiated TGCs, E8.5 neural-tube buckling, hard E9.5 ceiling) and Tan et al.'s retained developmental delays reinforce that omitting peri-implantation interface/mechanical organization introduces severe developmental failure modes. Neither preprint establishes mouse birth, primate/human continuity, or G2/G4 advancement.
- **Proposed candidate rows for `EVIDENCE.md` (do not promote without human review):**
  1. [Gurhan et al. (2026 preprint)](https://doi.org/10.64898/2026.11.17.767265) — unreviewed bioRxiv v1 mouse PRI-ExUt, zygote to E9.5 (~12% to E6.5; conditional 57.3%/29.6%/4.9% from E6.5 to E7.5/E8.5/E8.75–E9.5; 19.3% from selected E8.5 to E9.5; 0% past E9.5; 3-day lag; 57.1% aberrant EPC visceral-endoderm wrapping; reduced differentiated TGCs; E8.5 neural-tube buckling; mouse only, not birth or human).
  2. [Tan et al. (2026 preprint)](https://doi.org/10.64898/2026.11.20.767777) — unreviewed bioRxiv v1 mouse continuous zygote-to-early-organogenesis via BMP inhibition + metabolic optimization; abstract explicitly reports retained developmental delays and molecular differences vs *in vivo*; denominators unreviewed (full text gated by HTTP 403 on 2026-12-06).
