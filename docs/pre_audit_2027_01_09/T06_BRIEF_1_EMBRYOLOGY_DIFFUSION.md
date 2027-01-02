# UNSENT Specialist Review Brief 1 — Embryology, Niche Mechanics & 1D/3D Avascular Diffusion (`T06` Track 1)

**Status:** **UNSENT INTERNAL DRAFT** (`no_author_contact = true`; no author, institution, clinician, or reviewer has been contacted; sending requires a separate explicit owner instruction).
**Target reviewer role:** Developmental & reproductive biology, peri-implantation mechanobiology, and early embryonic transport biophysics ([UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md](../../UNSENT_TECHNICAL_REVIEW_PACKET_DRAFT_2026-12-06.md)).
**Authorship & epistemic boundary:** Personal hobby and learning open research software developed with substantial AI coding assistance. Computational benchmarks below are **agent-run**; [EVIDENCE.md](../../EVIDENCE.md) reflects a `2026-12-08` owner curation pass with independent external specialist review (`T05`/`T06`) still pending. Strictly non-clinical and non-protocol: `biological_gates_advanced: 0` (`G1`–`G8` unchanged), `clinical_setpoints: false`, `protocol_instruction: false`, `procurement_authorized: false`, `cross_species_pooling: false`.

---

## 1. Scientific Review Question

For the earliest machine-supported developmental interval (pre-implantation through peri-implantation into the avascular-to-vascular handoff wall, Gates `G1`/`G2`), does published evidence through `2027-01-02` distinguish between a continuous living-interface hybrid, staged support, or synthetic replacement — and do our quantitative mechanical-relaxation (Module 1B) and 1D/3D coupled reaction-diffusion (Module 2A + Wave G Study 3.1) bounds correctly identify the minimum discriminating observations required before selecting an architecture?

We ask for a claim-by-claim **accept / revise / insufficient** verdict only — not a feasibility guarantee, embryo-culture recipe, or protocol instruction.

---

## 2. Quantified Software & Biophysics Contributions (Zero Biological Gate Credit)

All core runtime models live in `src/wombmodels/` using 100% pure Python stdlib (`dependencies = []`) with deterministic SHA-256 receipts (`verify-bundle --strict`, exact-byte `rerun-bundle`). External 3D GPU checks live strictly under `scripts/colab/` and are verified point-by-point in pure stdlib (`< 1e-9` witness parity).

### A. Module 1B — Viscoelastic vs. Poroelastic Niche Relaxation (`niche-relaxation-benchmark`, `R-20`)
- **Models & verification:** Pure-stdlib `SLS/Zener`, `2-mode Prony`, `KWW`, and exact Fickian poroelastic (`tau ~ L^2/D`) constitutive solvers with analytic and `O(h^4)` composite-Simpson finite `4 s` ramp Boltzmann convolution (`8.45e-14` Prony ramp error; `4/4` synthetic BIC recovery with `RMSE <= 1e-8`).
- **Key quantitative discrimination:** Explains `Guo et al. (2026)`'s `~8.44×` apparent shift between `40 s` nanoindentation (`~9.28 s`) and `1,000 s` bulk rheometry (`~78.35 s`):
  - *Mechanism A (observation-window truncation):* Truncating broad-spectrum relaxation at `4 s` ramp + `40 s` hold collapses apparent `tau_1/2` by **`5.77×–9.40×`** under `P_inf = P(40 s)` endpoint normalization (`4.19×–6.03×` under unconstrained `40 s` SLS). On opt-in local `Guo 2026 Sup 10 I`, `KWW` wins BIC `3/3` and temporal CV `3/3` (`RMSE 0.0031–0.0155` vs. SLS `0.0297–0.0417`), reproducing `6.28×–10.59×` shifts zero-tuning.
  - *Mechanism B (single-diffusivity poroelastic scaling):* Over exact `Guo` Methods geometries (`R = 3 um`, `delta = 15 um`, `25 mm` plate / `h ~ 407 um`), pure `tau ~ L^2/D` predicts `400×–27,778×` (gap scale) to `6.94e5×–1.74e7×` (radial scale) — 2 to 6 orders of magnitude above `8.44×` — while leaving hybrid local poroelasticity partially confounded unless `>= 500–1,000 s` holds or multi-radius probe sweeps are measured.

### B. Module 2A — 1D Coupled 4-Species Avascular Reaction-Diffusion & Krogh PDE (`avascular-diffusion-benchmark`, `R-21`)
- **Models & verification:** Conservative FVM (`O2`, `Glc`, `Lac`, `CO2`) with Michaelis–Menten + Pasteur/Crabtree switching and safeguarded Davenport pH (`beta_buf in {0.0, 0.5}`), achieving `<= 5.29e-15` steady-state carbon conservation and `O(h^2)` / `O(dt^2)` analytic convergence (`3.80–4.00`).
- **Strictly species-separated comparators (`cross_species_pooling: false`):**
  - *Mouse (`Aguilera-Castrejon 2021`, `216` tracked cells):* Actual `5 mbar` roller-drum (`21% O2`, `pH_bath = 7.44`) yields nominal `R_O2 = 335.2 um` vs. `R_pH(beta=0.5) = 566.1 um` (oxygen limits first). Under explicitly labeled counterfactual `6.5 psi` (`448.16 mbar`) hyperbaric gas with fixed `5% CO2`, `pH_bath` drops `7.44 -> 7.27`, flipping failure to **acidosis before hypoxia** unless `F_CO2` scales down to `~3.42%`.
  - *Mouse (`Lokshtanov 2026`, strictly tagged `unreviewed_preprint`, held out of `EVIDENCE.md`):* `40% / 80% / 95% O2` extends `R_O2` `1.35×–2.04×` (`453.9–683.9 um`), while `R_pH(beta=0.5)` stays pinned at `550–553 um` and crosses below `R_O2`.
  - *Human (`O'Rahilly & Müller 2010` + `Jauniaux 2000`, `17.9 mmHg`, `5.5 mM Glc`):* Nominal `R_O2 = 122.0 um` (`CS5` diffusion-safe vs. `CS10` cardiac-onset breach across all presets).

### C. Wave G Study 3.1 — External 3D Morphometry, Occlusion & Krogh Clustering (`R-27`)
Executed on Colab Tesla T4 GPU (`JAX float64`, `1,105` coupled 3D Shortley-Weller FVM solves, `max_global_carbon_rel_residual = 3.31e-15`, `16/16` pure-stdlib witnesses `< 1e-9`; [COLAB_3D_REACTION_DIFFUSION_VALIDATION_2026-12-29.md](../COLAB_3D_REACTION_DIFFUSION_VALIDATION_2026-12-29.md)):
- **3D Morphometry & Cavitation (`3.1A`):** Prolate (`-15.9%`), oblate (`-37.1%`), and curved C-embryo critical radii are strictly bracketed by 1D cylinder/slab/sphere limits; eccentric blastocyst cavitation (`Bondarenko 2023`, `11.1%` cavity) gives `1.166×` (Mode `a`) / `1.098×` (Mode `b`) O2 relief under stress scaling.
- **3D Acidosis Crossover (`3.1B`):** Counterfactual `6.5 psi` fixed `5% CO2` creates `35.5%` **acidotic-yet-normoxic** volume in curved C-embryos (`b = 600 um`), rescued by isocapnic `3.42% CO2`; separated `unreviewed_preprint` `Lokshtanov` `80%–95% O2` yields `33.3%–37.6%` acidotic-yet-normoxic volume despite near-zero hypoxia.
- **Occlusion × External Resistance (`3.1C`):** Core-hot OCR contracts `R_O2` by `-16.0%` vs. shell-hot `+12.7%`; `50%` bottom-cap occlusion × `Bi = 2` collapses `R_O2` to **`37.9%`** (mouse, `127.03 um`) and **`25.7%`** (human, `31.42 um`).
- **3D Krogh Clustering & Helical Tortuosity (`3.1D`):** At identical capillary density, clustering (`eps / R_K = 0.40–0.55`) drives **`20.2%–32.3%`** human (`R_K = 60 um`) and **`18.9%–38.4%`** mouse (`R_K = 80 um`) hypoxia where 1D circular Krogh predicts `0%`; `96^3` human helical axial depletion produces focal venous hypoxia (`min O2 = 0.004831 mM`).

### D. The Unbridged `G2 -> G3` Chasm & Wave I Module 2C Scope
Live `2027-01-02` re-checks ([DATASET_STATUS_RECHECK_2027-01-02.md](DATASET_STATUS_RECHECK_2027-01-02.md)) confirm mouse continuous *ex utero* preprints (`Gurhan 2026`, `Tan/Yao/Sun 2026`) remain unreviewed bioRxiv v1 with `0%` progression past E9.5 (`57.1%` aberrant EPC wrapping), `GSE263528` (`Bi 2026`) SRA runs remain non-public, and human `Week 3 -> Week 22` has **`0`** living ex-utero support sources. Wave I introduces pure-stdlib Module 2C (`src/wombmodels/physics/vascular_onset.py`, in progress) to bound the missing avascular-to-vascular transition (`Renkin-Crone` axial-radial Krogh depletion, Murray-law `0.1–1.5 Pa` endothelial shear window, and Starling transcapillary edema) strictly separated between mouse (`E8.5–E12.5`) and human (`CS8 -> Wk 14–16`).

---

## 3. Interactive Verification — Live Explorer Deep-Links

Open locally (`python3 -m http.server --directory docs/explorer 8080`) or via GitHub Pages once merged to `main` (`https://dylanstechmann.github.io/artificial-womb-models/`):

- **54-Source Species × Stage Chasm Atlas:** [Studio 1 — Atlas](../explorer/index.html#studio=evidence&preset=atlas) (`#studio=evidence&preset=atlas`)
- **Live 1D FVM PDE — Mouse `5 mbar` Baseline:** [Studio 2 — Mouse 5 mbar](../explorer/index.html#studio=diffusion&preset=mouse_aguilera_21pct_5mbar) (`#studio=diffusion&preset=mouse_aguilera_21pct_5mbar`)
- **Live 1D FVM PDE — Counterfactual `6.5 psi` Acidosis:** [Studio 2 — 6.5 psi Acidosis](../explorer/index.html#studio=diffusion&preset=mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2) (`#studio=diffusion&preset=mouse_counterfactual_hyperbaric_21pct_6p5psi_fixed5co2`)
- **Live 1D FVM PDE — Human `CS5–CS14` (`Jauniaux 2000`):** [Studio 2 — Human CS5–CS14](../explorer/index.html#studio=diffusion&preset=human_jauniaux_17p9mmHg_5p5mM) (`#studio=diffusion&preset=human_jauniaux_17p9mmHg_5p5mM`)
- **Wave G 3D GPU Morphometry & Krogh Clustering:** [Studio 2 — Wave G 3D](../explorer/index.html#studio=diffusion&preset=waveg) (`#studio=diffusion&preset=waveg`)
- **Live Module 1B Niche Relaxation (`40 s` vs. `1,000 s`):** [Studio 2 — Niche Mechanics](../explorer/index.html#studio=diffusion&preset=niche) (`#studio=diffusion&preset=niche`)

---

## 4. Requested Specialist Decisions (`accept / revise / insufficient`)

1. **Same-unit `D/M/P` baseline (`R-01`, `R-06`, `R-12`, `R-18 [Yu 2026]`):** Do you concur that inspected `T02` early-stage candidates (`947` rows, `0` same-unit IDs), `Bower 2026` (`G1`), `Richards 2025` (avascular organoids), `Mikoshiba 2026` (mouse AVE anisotropic compression grounding `T34`), and `Yu 2026` (mouse Day-5 blastoid resorption) leave `G1` unselected and `G2` unestablished?
2. **Niche characterization discriminator (`R-20`):** Before comparing hydrogel nanoindentation against bulk rheometry in `G1/G2` niche design, should matched-duration holds (`>= 500–1,000 s`) and multi-radius probe sweeps (`tau ~ R^2/D` vs. radius-invariant viscoelasticity) be mandatory minimum observables?
3. **Diffusion vs. acidosis & Krogh clustering limits (`R-21`, `R-27`):** Do the `5 mbar` vs. counterfactual `6.5 psi` respiratory-acidosis distinction, `50%` bottom-cap occlusion × `Bi = 2` collapse, and `eps / R_K >= 0.40` capillary-clustering hypoxia cliff accurately frame the `G2` vascular-handoff boundary without setting culture parameters?
4. **Module 2C (`G2 -> G3` vascular onset) framing:** Which single coupled physical failure mode between `CS8` and `Week 14` (cardiac-output `Da/Pe` depletion, endothelial wall-shear window, or Starling interstitial edema) is the highest-priority discriminator to benchmark next?

**Primary source & software credits:** Aguilera-Castrejon et al. (2021), Bondarenko et al. (2023), Jauniaux et al. (2000), O'Rahilly & Müller (2010), Guo et al. (2026), Mikoshiba et al. (2026), Bower et al. (2026), Richards et al. (2025), Yu et al. (2026), Song et al. (2026), Bi et al. (2026), Shortley & Weller (1938), Krogh (1919), Davenport (1974), JAX (Bradbury et al., external only); separated unreviewed preprints Lokshtanov et al. (2026), Gurhan et al. (2026), and Tan/Yao/Sun et al. (2026).
