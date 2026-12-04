# Offer Record Selection for `site`

## Status

- Proposed feature
- Scope: Authority Service record selection (discovery, search, `id:` lookup, details, Browse) for `site`
- Goal: let a reviewer find and select a `site` record in the Shape Shifter Search/Browse workspace

## Summary

Let a type that is not a simple classifier declare how record selection reads it, and use this to offer `site`. Add literal substring matching to interactive `site` search, and allow a Browse row limit per type so that the full `site` list can be loaded. Existing `site` export verification does not change.

## Problem

Shape Shifter's review workspace reports `Record selection is not available for remote type 'site'.` The reviewer is left with the candidate grid, so a site that ranked matching did not return cannot be searched or browsed for in the workspace.

Record selection serves only entities marked `reconciliation: simple` in `table_specs`. `site` has its own matching strategy and is not marked, so discovery never lists it. Adding `site` under `options:record_selection:types` does not help: startup rejects an enabled capability for a type that is not a simple classifier.

## Scope

- Make `site` selectable: discovery, interactive search, `id:` lookup, details by URI, and Browse.
- Give `site` interactive search the literal substring matching that classifiers have.
- Allow `browse_max_rows` and `browse_max_bytes` to be set for one type.

## Non-Goals

- Property hints (coordinates, national ID, place name) in interactive search. Marked requests continue to reject `properties`.
- Extra record fields such as national ID or coordinates in search results, details, or Browse.
- Server-side filtering or paging for Browse.
- Offering record selection for other types with their own strategies.
- Changes to batch matching, `site` export verification, or SIMS policy.

## Current Behavior

- `selectable_types()` in [record_selection.py](../../src/record_selection.py) returns only the simple classifier keys. Policy loading, discovery, and interactive search all depend on it.
- Lists and lookups read `authority.<type>` and expect a `label` column and, optionally, a `description` column. `authority.site` has `site_id`, `label`, and `site_description`.
- The `site` strategy inherits `find_interactive_candidates`, which runs its regular matching without properties. That uses `authority.fuzzy_site`, a trigram similarity search. A part of a long name can fall below the similarity limit.
- Browse limits are the same for every type: 500 rows and 1,048,576 bytes by default.
- `POST /reconcile/verify-candidates` handles `site` through its own path, which requires the registered strategy and SIMS `bind_existing`. It does not read `options:record_selection`.

Size of `authority.site`, measured read-only on `sead_staging` on 2026-12-03:

| Measure | Value |
|---|---|
| Rows | 3,462 |
| Distinct labels | 3,454 |
| Approximate list size with ID, URI, name, and description | 0.67–0.71 MB |

The size was estimated from the records rendered as JSON by PostgreSQL, not from a service response. Production size has not been measured.

## Proposed Design

### Declaring a selectable type

A non-classifier type becomes selectable by declaring a selection projection in its resource specification: the view, ID column, label column, and optional description column. `site` declares `authority.site`, `site_id`, `label`, and `site_description`.

The selectable types are then the simple classifiers plus the types with a declared projection. A type still needs its own `options:record_selection:types` entry before any capability is served. Startup continues to reject an enabled capability for a type that is neither.

Records keep the current version 1 shape: `id`, `target_id`, `type`, `name`, optional `description`. The URI stays `<id_base>site/<site_id>`.

### Interactive search

Marked `site` search returns literal, case- and accent-insensitive substring matches on the site name together with the fuzzy-ranked candidates, within the requested limit. This is the behavior classifiers already have. Unmarked batch matching is unchanged.

### Browse limits

`options:record_selection:types:<type>` may set `browse_max_rows` and `browse_max_bytes`. A type without them uses the shared limits. Discovery already reports both limits for each type, so the response shape does not change.

The shipped `site` entry sets `browse_max_rows: 5000` and keeps the shared byte limit. A list over either limit still returns `409 too_large_to_browse` with no items.

### Export verification

`site` keeps its existing verification path and outcomes. The `export_verification_supported` switch does not control it. The `site` entry sets it to `true`, and startup rejects `false`, so that discovery cannot report verification as unavailable while the endpoint still performs it.

## Alternatives Considered

| Alternative | Reason not chosen |
|---|---|
| Mark `site` as `reconciliation: simple` | `site` is not a simple classifier. The marker brings the classifier contract and generated objects, and `site` matching depends on its own strategy and queries. |
| Add a `site` special case in `record_selection.py` | Smaller now, but the next non-classifier type would need another branch. |
| Search and `id:` lookup only, without Browse | Needs no limit change and remains the fallback if Browse performs badly. It leaves part of the reported problem unsolved. |
| Raise the shared Browse row limit | Would also change the limit for every classifier. |
| Server-side filtering or paging | A new API contract and client work. The measured list fits in one response. |

## Risks And Tradeoffs

- **Growth.** The staging list uses about two thirds of the byte limit. More sites or longer descriptions will make Browse report `too_large_to_browse`. Search and `id:` lookup keep working. Raising the limit or adding paging is then a separate decision.
- **Browser performance.** It is assumed that the Shape Shifter Browse grid and its local filtering stay usable with about 3,500 rows. This has not been tested.
- **Telling sites apart.** Some labels repeat, and records show only name, ID, and description. If reviewers cannot choose reliably, extra display fields need their own change.
- **Search cost.** Substring matching adds a query over the site names. Its response time has not been measured.

## Testing And Validation

- Automated tests for discovery, search, lookup, details, and Browse for `site`, and for per-type limits and their fallback.
- Automated tests that `site` verification outcomes and unmarked `site` matching are unchanged.
- Against a database with `authority.site`: measure 100 warm interactive searches through the Shape Shifter backend, as [Operations](../OPERATIONS.md#record-selection-browse-details-interactive-search-verification) requires for each type. p95 must be at most 2000 ms.
- In the Shape Shifter workspace: search, `id:` lookup, Browse, stage, and save a `site` decision, then export it. Record the Browse response size and load time.

## Acceptance Criteria

- `P-AC-1` `GET /records/types` lists `site` with the configured capabilities and its effective Browse limits.
- `P-AC-2` Marked search for part of a site name returns sites whose name contains that text, ignoring case and accents, and never more than the requested limit.
- `P-AC-3` `id:` lookup and details return the matching site with its name, description, and `<id_base>site/<site_id>` URI. An unknown ID returns `record_not_found`.
- `P-AC-4` `GET /records/site` returns the complete list on `sead_staging`. A list over the `site` limits returns `409 too_large_to_browse` with no items.
- `P-AC-5` A type without its own limits keeps the shared Browse limits. An enabled capability for a type that is neither a simple classifier nor declares a projection still fails startup.
- `P-AC-6` `site` export verification and unmarked batch matching behave as before.
- `P-AC-7` In the Shape Shifter workspace, a reviewer can find a `site` record, save it as an accepted decision, and export it. This needs no Shape Shifter code change (assumption).
- `P-AC-8` The interactive search measurement meets the p95 limit. If it does not, `site` search stays disabled in the shipped configuration.

## Open Questions

- How many sites does production hold, and does the list fit the proposed limits there? Answer before enabling Browse for `site` in production.
- Are name and description enough to choose between similar sites? Answer during the workspace check.

## Final Recommendation

Let `site` declare a selection projection, add substring matching to its interactive search, and give it a Browse limit of 5,000 rows. Keep its export verification as it is. Add richer record fields or paging only if the workspace check or list growth shows they are needed.
