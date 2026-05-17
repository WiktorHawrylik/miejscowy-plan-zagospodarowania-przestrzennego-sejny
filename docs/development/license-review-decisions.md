# License Review Decisions

> This page is generated from `docs/development/license-review-decisions.csv` by `.agents/skills/license-audit/scripts/generate_review_decisions_markdown.py`.
> Edit the CSV, then rerun the license audit workflow to refresh this page.

## Summary

- Documented decisions: 4
- Approved decisions: 4
- Other decisions: 0

## Decisions

| Name | Version | License | Decision | Reviewed By | Reviewed On | Reference | Rationale |
| --- | --- | --- | --- | --- | --- | --- | --- |
| certifi | 2026.1.4 | Mozilla Public License 2.0 (MPL 2.0) | APPROVED | WiktorHawrylik | 2026-04-05 | [Source](https://www.gnu.org/licenses/license-list.html#MPL-2.0) | MPL-2.0 used as library dependency only; no source modification; compatible with AGPL distribution |
| hypothesis | 6.151.6 | MPL-2.0 | APPROVED | WiktorHawrylik | 2026-04-05 | [Source](https://www.gnu.org/licenses/license-list.html#MPL-2.0) | Test-only dependency; not linked into distributed artifact |
| pathspec | 1.0.4 | Mozilla Public License 2.0 (MPL 2.0) | APPROVED | WiktorHawrylik | 2026-04-05 | [Source](https://www.gnu.org/licenses/license-list.html#MPL-2.0) | MPL-2.0 used as library dependency only; no source modification |
| orjson | 3.11.8 | MPL-2.0 AND (Apache-2.0 OR MIT) | APPROVED | WiktorHawrylik | 2026-04-22 | [Source](https://www.gnu.org/licenses/license-list.html#MPL-2.0) | Runtime library used unmodified; MPL obligations stay file-scoped and do not conflict with AGPL distribution for this project |
