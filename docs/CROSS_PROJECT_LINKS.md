# Cross-project links (link-only)

This repository's habitat fixtures are synthetic software inputs shaped like a
site-comparison export. The links below record context for the owner's other
projects. They are **link-only**: no code, fixture, pin, receipt, coordinate,
lesson text or result is imported, copied or reproduced from these projects,
and nothing here is an endorsement, review, integration test or readiness
claim. Every fixture value in this repository remains invented dimensionless
bookkeeping.

## habitat-resource-sandbox

- Producer of the `synthetic-habitat-support-interface-input/1` document shape
  consumed by `wombmodels habitat-interface`, `habitat-stress-matrix`,
  `habitat-duty-sweep` and `habitat-occupancy-rollup`. The producer exports it
  from `site_comparison.py --support-interface-out` with source schema
  `synthetic-habitat-site-comparison/1`.
- The fixtures under `examples/` here are hand-made synthetic documents in that
  shape. This repository imports no habitat code, discovers no sibling
  repository and converts no units; only the explicit input file is read.

## open-construction-equipment

- Modeled-only construction and operating-cycle evidence. The
  `component-manifest.json` pin
  `e295a1fd6c7e1519a96bbef4bf86736b5f6d16b393f0f9151eaa8df93b44c736` is
  quoted for identification only; no manifest bytes, CAD, schedule or firmware
  is copied into this repository.

## rural-florida-agriculture

- Farm water handoff exchange (`--water-handoff-out`) pairing a farm report
  with a reservoir-capacity handoff. The habitat farm-water fixture here
  (`examples/habitat_farm_water_fixture.json`) mirrors only that declared
  shape at the document level, with an explicitly null `report_sha256`; it
  embeds no farm report bytes and keeps the farm withdrawal as its own site
  row and clock.

## uniStemCourseSimulators

- `agriculture-construction-habitats` lesson 13
  (`agriculture-construction-habitats-13`, the cross-ledger reconciliation
  lab). Link-only context for keeping separate clocks, ledgers
  and review status distinct; no lesson text, worksheet, fixture or course
  byte is imported.

## open-perfusion-rig

- Open perfusion hardware and software context for the organ-support side of
  the portfolio. Link-only; no firmware, hardware, CAD, protocol or credential
  bytes are imported, and no perfusion setpoint or device control is defined
  here.

## base-editing-hub

- Shared CRISPR, DNA base-editing, prime-editing, and pre-implantation/IVF
  genetics reference ([`applications/artificial-wombs-and-ivf.md`](https://github.com/dylanstechmann/base-editing-hub/blob/main/applications/artificial-wombs-and-ivf.md),
  successor hub to `base-editing-evidence`). Covers PGT selection vs editing
  trade-offs, DSB chromosomal risk vs embryo GOTI SNV benchmarks, and mosaicism
  literature. Link-only; no editing protocol, guide, or runtime coupling enters
  this repository's ectogenesis models.

## Boundaries

- No cross-project pipeline is executed, no sibling repository is read at
  runtime, and no cross-project value enters a published bundle.
- Mentions of another project's pinned digest are identifiers, not
  reproductions; re-derive the digest from that project if it must be checked.
- These links describe synthetic hobby and learning projects. They are not
  life-support validation, construction authorization, agronomic advice or
  clinical guidance.
