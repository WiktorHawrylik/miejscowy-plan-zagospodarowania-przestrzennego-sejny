# Roadmap

This page tracks the next major slices for Sejny Buildability Atlas.

## Source completeness

- [ ] Add automated discovery for older MPZP acts whose PDFs still need manual enrichment.
- [ ] Build a controlled reconstruction workflow for the 2003 gmina-wide legacy plan and later amendments.
- [ ] Add public WZ discovery for BIP and other official publication channels.

## Rule extraction

- [ ] Parse richer zoning constraints from source text: height, roof, biologically active area, building line, and intensity.
- [ ] Attach page hints and structured citations instead of summary-only excerpts.
- [ ] Introduce confidence scoring for legacy geometry and OCR-derived statements.

## Data validation

- [ ] Add contract tests that compare WFS `hits` counts with ingested parcel counts on every refresh.
- [ ] Add geometry validity repair and diagnostics for malformed parcel or plan polygons.
- [ ] Add regression fixtures for parcels that cross multiple zones.

## UI and product

- [ ] Display parcel-side lists of all intersecting zones, not only the dominant one.
- [ ] Add map filters by precinct, plan, and coverage status.
- [ ] Add a public-facing disclaimer card that explains legal limitations and manual verification requirements.

## Operations

- [ ] Turn publish into an incremental synchronization job.
- [ ] Add recurring refresh automation for WFS snapshots and source-document checks.
- [ ] Add deployment manifests for a hosted API plus static frontend.
