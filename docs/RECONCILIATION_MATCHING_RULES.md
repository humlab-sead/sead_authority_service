# How records are matched

This document states how SEAD Authority Service computes and returns a candidate list for a reconciliation request.

## Glossary

### Reconciliation Service

The **reconciliation service** is the SEAD Authority Service component that handles reconciliation requests. The service follows the OpenRefine reconciliation API conventions.

### Reconciliation Request

A **reconciliation request** is an inquiry to the reconciliation service to find candidate matches for a given record. A request includes this information about the record:

## What a candidate is

A match attempt returns a short list of candidates. A candidate is one SEAD record the service
thinks may be the one you mean. Each candidate has:

| Field   | Meaning                                                                                                            |
|---------|--------------------------------------------------------------------------------------------------------------------|
| `name`  | The label of the record this candidate points to.                                                                  |
| `score` | 0–100. Orders the list. Not a probability.                                                                         |
| `match` | `true` or `false`. Derived from `score` compared with the configured thresholds. An exact label is always a match. |
| `id`    | The record's permanent identifier.                                                                                 |

`match` is advice, not an action. The service does not change your data. You accept or reject
the candidate in Shape Shifter or OpenRefine, and your data changes only when you do.

`score` and the thresholds share one scale: a threshold of 0.90 in configuration is the 90 shown
here. Raising a threshold marks fewer candidates as matches; it does not change the scores. For
classifiers the threshold is compared with label similarity rather than the shown score, so
description text can raise a score without producing a match. The thresholds are listed under
[Settings](#settings).

`score` and `match` are per entity type. The same text can score differently against two types.
OpenRefine autocomplete returns no `match`, only a `score`.

## Two families

| Family | Types | Why |
| --- | --- | --- |
| Configured classifiers and lookups | Fixed vocabularies: activity types, sample types, site types, units, colours, taxa ranks, and the vocabularies marked as lookups | Same shape, so one rule set, driven by configuration |
| Specialised matchers | `site`, `location`, `administrative_region`, `method`, `dimension`, `sampling_context`, `bibliographic_reference` | Each carries something other than a label, so each has its own rule |

## Entity types at a glance

| Entity type | What is compared | Marked as a match when |
| --- | --- | --- |
| Classifiers and lookups | Label | Exact label, or label similarity of 90 or more |
| `site` | National identifier, name, coordinates, place name | Exact name, or 90 or more after boosts |
| `location` | Place name | Exact name, or 90 or more |
| `administrative_region` | Place name, administrative regions only | Exact name, or 90 or more |
| `method` | Name, abbreviation | Exact name, or 90 or more |
| `dimension` | Name, abbreviation | Exact name, or 90 or more |
| `sampling_context` | Name | Exact name, or 90 or more |
| `bibliographic_reference` | ISBN, DOI, full text, authors, year | 99 or more, which needs an exact identifier or text |

A type scores only on the properties listed in its own section. A property it does not use is
ignored, not rejected.

## What the comparison ignores

- **Letter case** and **accents**: `Café` and `cafe` are the same.
- Not word order or extra words: `bear, brown` scores lower against `brown bear`.
- Weak candidates are dropped before you see them. The floor is 30 %.
- At most 10 candidates are returned unless the caller asks for more.

## Configured classifiers and lookups

These are the fixed vocabularies. One rule set covers all of them.

- A candidate is offered when its label similarity reaches 30 %.
- Ties are broken by label similarity, then by the label text.
- A candidate is marked as a match when its label equals your text, or its label similarity
  reaches 90 %.
- Description text never causes a match. A description-only candidate is offered, never matched.
- **Duplicate labels:** if two records share a label, neither candidate is marked as a match.
  You choose.
- **`rdb_code` only** also compares descriptions: a candidate is offered at 50 % description
  similarity, and its score gains 0.15 × description similarity. A match still needs the label.
- **Property `context`:** for types with a parent, supply the parent label. Matching candidates
  are marked `context_match: true`. If nothing matches in that parent, the candidates are
  returned unfiltered with `context_match: false`, and none is marked as a match.
- **Shape Shifter** interactive search also offers labels that merely contain your text.
  **OpenRefine** autocomplete offers labels that start with it. Other types use normal search.

## `site`

Four kinds of information can identify a site. Three of them are properties.

1. **`national_id`:** looked up exactly. A hit is returned alone at 100, and no name search runs.
   A wrong identifier returns that wrong site.
2. **The query text:** compared with site names, at the 30 % floor.
3. **`latitude` and `longitude`:** both together give up to **+20** for being close. The boost is
   full at 0 km and reaches zero at 10 km. Distance is a straight line on the map, and is shown
   on the candidate.
4. **`place_name`:** a recorded location name resembling yours gives up to **+10**, only above
   30 % similarity.

Boosts add to the name score and stop at 100. A poor name match can therefore outrank a better
one when coordinates or a place name are supplied.

Two quirks: a coordinate of 0 counts as not supplied, and place-name comparison does not ignore
case or accents.

## `location` and `administrative_region`

Place name only, at the 30 % floor. `administrative_region` keeps administrative region records
and ignores the rest. Neither scores on a property: `location` declares `place_name` but does not
rank on it, and `administrative_region` declares none.

## `method` and `dimension`

Name or abbreviation. A matching abbreviation scores 100. The name search runs as well, so both
can appear together.

| Type | Property | Effect |
| --- | --- | --- |
| `method` | `method_abbreviation` | Exact abbreviation, score 100 |
| `dimension` | `dimension_abbreviation` | Exact abbreviation, score 100 |

## `sampling_context`

Name only, at the 30 % floor. The description is shown but not ranked on. No properties.

## `bibliographic_reference`

Strongest signal first; the best score per record is kept.

| Step | Result |
| --- | --- |
| Exact `isbn`, `doi`, `bugs_reference`, `full_reference`, or `title` with `year` | 100 |
| Wording shared with `full_reference`, or with `authors` when `year` also matches | At least 80 |
| Whole-reference similarity, when the list is still short | At most 70 |

ISBN comparison ignores hyphens and case. DOI comparison ignores case and a leading
`https://doi.org/`. Title and year must both be exact.

A candidate is marked as a match at 99 or more, so only an exact identifier or exact text
qualifies. See [Known limitations](#known-limitations) before you rely on this type.

## Types not offered

| Type | Status |
| --- | --- |
| `geonames` | External place lookup. Not offered. |
| `taxon` | Placeholder. Returns nothing. |
| `modification_type` | Language-model classification. Not offered. |

## Settings

Set by an administrator in `config/config.yml`. Change them there, not in the database.

| Setting | Value | Controls |
| --- | --- | --- |
| `options:auto_accept_threshold` | 0.90 | Score that marks a candidate as a match |
| `options:reconciliation:label_threshold` | 0.30 | Label floor for classifiers |
| `options:reconciliation:description_threshold` | 0.50 | Description floor for `rdb_code` |
| `description_match_weight` (`rdb_code`) | 0.15 | Description's share of the score |
| `policy:site:proximity_boost:very_near_distance_km` | 0.20 | Boost at 0 km |
| `policy:site:proximity_boost:to_far_distance_km` | 10.0 | Distance where the boost reaches 0 |
| `policy:site:place_name_similarity_boost:similarity_threshold` | 0.30 | Place-name floor for a boost |
| `policy:site:place_name_similarity_boost:max_boost` | 0.10 | Largest place-name boost |

Classifier results do not depend on the database's `pg_trgm` settings. The specialised matchers
do, for dropping weak candidates.

## Known limitations

Current defects. Do not plan around them.

- `bibliographic_reference` fails in batch reconciliation: the search step and the conversion
  step disagree about the result format.
- `bibliographic_reference` calls a database function form this schema does not generate, so its
  partial and whole-reference steps fail.
- `administrative_region` passes a single number where the location search expects a list, so
  its filter call fails.
- `site` ignores coordinates of 0, so a site on the equator or prime meridian gets no boost.
- A code comment on `site` says 1 km to 100 km; the configured range is 0 km to 10 km.

## For maintainers

| Where | What |
| --- | --- |
| `src/strategies/strategy.py`, `configured_classifier.py` | Candidate conversion, match rule, duplicate labels, descriptions |
| `src/strategies/<type>.py` | Per-type rules |
| `src/resources/*.yml` | Per-type search text and properties |
| `schema/templates/entity.sql.jinja2` | Generated classifier search functions |
| `config/entities.yml`, `config/config.yml` | Markers, thresholds, weights |

Change this page in the same commit as a rule change. The site boost values are also copied into
`docs/MCP Server/config-template.yml`, a design template that nothing reads at runtime.
