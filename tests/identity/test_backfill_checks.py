"""Tests the checks that compare SEAD with SIMS. They use no database."""

import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from uuid import UUID

import pytest

from src.identity_backfill.checks import Finding, check_conflicts, check_coverage, check_preconditions
from src.identity_backfill.entity_set import EntitySet, TrackedEntity
from src.identity_backfill.sead_state import EntityRows, EntityType, SeadState, SequenceState
from src.identity_backfill.sims_state import Identity, SimsState

ROOT = Path(__file__).resolve().parents[2]

SITE = TrackedEntity("site", "tbl_sites", "site_id", "site_uuid")
UNIT = TrackedEntity("unit", "tbl_units", "unit_id", "unit_uuid")
ENTITY_SET = EntitySet("Test Model", "1", entities=(SITE, UNIT), without_table=(), untracked=())
ENTITY_TYPES = (EntityType("site", "tbl_sites", "site_uuid"), EntityType("unit", "tbl_units", "unit_uuid"))


def uid(number: int) -> UUID:
    return UUID(int=number)


def sead(site: list | None = None, unit: list | None = None, **changes) -> SeadState:
    """Return a SEAD state. By default it has site 1 and 2 and unit 0, and nothing is wrong with it."""
    state = SeadState(
        entities=(
            EntityRows(SITE, rows=tuple([(1, uid(1)), (2, uid(2))] if site is None else site)),
            EntityRows(UNIT, rows=tuple([(0, uid(10))] if unit is None else unit)),
        ),
        entity_types=ENTITY_TYPES,
    )
    return replace(state, **changes)


def identity(entity_type: str, aggregate_id: int | None, number: int, state: str = "materialized") -> Identity:
    return Identity(entity_type, aggregate_id, uid(number), state)


def sims(*identities: Identity, allocators: dict[str, int] | None = None) -> SimsState:
    return SimsState(identities, {"site": 3, "unit": 1} if allocators is None else allocators)


MATCHING = (identity("site", 1, 1), identity("site", 2, 2), identity("unit", 0, 10))


def lines(findings: list[Finding]) -> list[str]:
    return [finding.describe() for finding in findings]


def with_entity(state: SeadState, index: int, **changes) -> SeadState:
    entities = list(state.entities)
    entities[index] = replace(entities[index], **changes)
    return replace(state, entities=tuple(entities))


def test_a_consistent_state_has_no_findings() -> None:
    state = sead(sequences=(SequenceState("tbl_child", "id", "seq_a", 1, None), SequenceState("tbl_other", "id", "seq_b", 6, 5)))

    assert check_preconditions(state) == []
    assert check_conflicts(state, sims(*MATCHING)) == []
    assert check_conflicts(state, sims()) == []
    assert check_coverage(ENTITY_SET, state, sims(*MATCHING)) == []


@pytest.mark.parametrize(("site_id", "reserved"), [(4234, False), (4235, True), (5531, True), (5532, False), (0, False)], ids=str)
def test_reserved_site_ids(site_id: int, reserved: bool) -> None:
    findings = lines(check_preconditions(sead(site=[(site_id, uid(1))])))

    assert findings == ([f"reserved_site_id: site: 1 [{site_id}]"] if reserved else [])


def test_the_reserved_range_applies_only_to_sites() -> None:
    assert check_preconditions(sead(unit=[(4235, uid(10))])) == []


@pytest.mark.parametrize(
    ("missing", "expected"),
    [
        ("tbl_sites", "missing_table: site (tbl_sites)"),
        ("tbl_sites.site_uuid", "missing_column: site (tbl_sites.site_uuid)"),
    ],
)
def test_missing_table_or_column_is_a_precondition_and_coverage_finding(missing: str, expected: str) -> None:
    state = with_entity(sead(), 0, missing=(missing,), rows=((1, None),) if "." in missing else ())

    assert lines(check_preconditions(state)) == [expected]
    coverage = lines(check_coverage(ENTITY_SET, state, sims(*MATCHING)))
    assert expected in coverage
    assert not any(line.startswith(("uuid_mismatch", "missing_uuid")) for line in coverage)


def test_missing_record_table_is_reported_once() -> None:
    state = sead(entity_types=(), missing_record_tables=("tbl_tracked_entity_types",))

    assert lines(check_preconditions(state)) == ["missing_table: tbl_tracked_entity_types (tbl_tracked_entity_types)"]
    assert lines(check_coverage(ENTITY_SET, state, sims(*MATCHING))) == lines(check_preconditions(state))


def test_row_without_uuid() -> None:
    assert lines(check_preconditions(sead(site=[(1, None), (2, uid(2))]))) == ["missing_uuid: site: 1 [1]"]


@pytest.mark.parametrize(
    ("site", "unit", "expected"),
    [
        ([(1, uid(1)), (2, uid(1))], None, ["shared_uuid: site: 2 [1, 2]"]),
        (None, [(0, uid(2))], ["shared_uuid: site: 1 [2]", "shared_uuid: unit: 1 [0]"]),
    ],
)
def test_uuid_shared_by_two_rows(site: list | None, unit: list | None, expected: list[str]) -> None:
    assert lines(check_preconditions(sead(site=site, unit=unit))) == expected


def test_column_default() -> None:
    state = with_entity(sead(), 0, defaulted=("site_id", "site_uuid"))

    assert lines(check_preconditions(state)) == [
        "column_default: site (tbl_sites.site_id)",
        "column_default: site (tbl_sites.site_uuid)",
    ]


@pytest.mark.parametrize(
    ("next_value", "highest", "code"),
    [
        (1, None, None),
        (2, None, "sequence_not_reset"),
        (6, 5, None),
        (5, 5, "sequence_behind"),
        (1, 0, None),
    ],
)
def test_sequences_outside_the_entity_set(next_value: int, highest: int | None, code: str | None) -> None:
    findings = check_preconditions(sead(sequences=(SequenceState("tbl_child", "id", "child_seq", next_value, highest),)))

    assert [(finding.code, finding.subject) for finding in findings] == ([(code, "tbl_child")] if code else [])
    if code:
        assert "child_seq" in findings[0].detail


@pytest.mark.parametrize(
    ("identities", "expected"),
    [
        ([identity("site", 1, 1), identity("site", 1, 99)], "multiple_identities: site: 1 [1]"),
        ([identity("site", 1, 99)], "uuid_mismatch: site: 1 [1]"),
        ([identity("site", 77, 1)], "uuid_used_elsewhere: site: 1 [1]"),
        ([identity("unit", 1, 1)], "uuid_used_elsewhere: site: 1 [1]"),
        ([identity("site", 1, 1, "invalidated")], "invalidated_identity: site: 1 [1]"),
        ([identity("site", 1, 1, "allocated")], "unfinished_identity: site: 1 [1]"),
        ([identity("site", 1, 1, "pending_materialization")], "unfinished_identity: site: 1 [1]"),
    ],
)
def test_conflicts(identities: list[Identity], expected: str) -> None:
    assert lines(check_conflicts(sead(), sims(*identities))) == [expected]


def test_conflicts_are_found_for_id_zero() -> None:
    assert lines(check_conflicts(sead(), sims(identity("unit", 0, 99)))) == ["uuid_mismatch: unit: 1 [0]"]


def test_findings_list_twenty_ids_and_the_total() -> None:
    [finding] = check_preconditions(sead(site=[(number, None) for number in range(25, 0, -1)]))

    assert finding.ids == tuple(range(1, 21))
    assert finding.total == 25
    assert finding.describe().endswith("20, ...]")


@pytest.mark.parametrize(
    ("identities", "expected"),
    [
        (MATCHING[1:], "missing_identity: site: 1 [1]"),
        ((*MATCHING, identity("site", 1, 99)), "multiple_identities: site: 1 [1]"),
        ((identity("site", 1, 99), *MATCHING[1:]), "uuid_mismatch: site: 1 [1]"),
        ((*MATCHING[:2], identity("unit", 0, 99)), "uuid_mismatch: unit: 1 [0]"),
    ],
)
def test_coverage_of_rows(identities: tuple[Identity, ...], expected: str) -> None:
    assert lines(check_coverage(ENTITY_SET, sead(), sims(*identities))) == [expected]


def test_coverage_reports_a_row_without_uuid_as_mismatch() -> None:
    state = sead(site=[(1, None), (2, uid(2))])

    assert lines(check_coverage(ENTITY_SET, state, sims(*MATCHING))) == ["uuid_mismatch: site: 1 [1]"]


def test_coverage_ignores_the_lifecycle_state() -> None:
    identities = (identity("site", 1, 1, "allocated"), identity("site", 2, 2, "invalidated"), MATCHING[2])

    assert check_coverage(ENTITY_SET, sead(), sims(*identities)) == []


@pytest.mark.parametrize(
    ("allocators", "expected"),
    [
        ({"site": 3, "unit": 1}, []),
        ({"site": 100, "unit": 1}, []),
        ({"site": 2, "unit": 1}, ["allocator_behind: site (next ID 2 is not above the highest ID 2)"]),
        ({"unit": 1}, ["allocator_missing: site"]),
    ],
)
def test_coverage_of_allocators(allocators: dict[str, int], expected: list[str]) -> None:
    assert lines(check_coverage(ENTITY_SET, sead(), sims(*MATCHING, allocators=allocators))) == expected


def test_an_empty_table_still_needs_an_allocator() -> None:
    findings = lines(check_coverage(ENTITY_SET, sead(unit=[]), sims(*MATCHING[:2], allocators={"site": 3})))

    assert findings == ["allocator_missing: unit"]


def test_sims_only_identities_are_information_and_raise_the_needed_allocator() -> None:
    identities = (*MATCHING, identity("site", 9, 99, "allocated"), identity("other", None, 98))

    findings = check_coverage(ENTITY_SET, sead(), sims(*identities, allocators={"site": 9, "unit": 1}))

    assert lines(findings) == [
        "allocator_behind: site (next ID 9 is not above the highest ID 9)",
        "info sims_only: other: 1 [...]",
        "info sims_only: site: 1 [9]",
    ]
    assert [finding.informational for finding in findings] == [False, True, True]


def test_recorded_uuid_that_is_not_in_its_table() -> None:
    state = sead(records=(("site", uid(1)), ("site", uid(10)), ("unit", uid(10))))

    assert lines(check_coverage(ENTITY_SET, state, sims(*MATCHING))) == [f"recorded_uuid_missing: site: 1 [{uid(10)}]"]


@pytest.mark.parametrize(
    ("entity_types", "expected"),
    [
        (ENTITY_TYPES[:1], ["entity_type_missing: unit (tbl_units.unit_uuid)"]),
        ((*ENTITY_TYPES, EntityType("new", "tbl_new", "new_uuid")), ["entity_type_extra: new (tbl_new.new_uuid)"]),
        (
            (ENTITY_TYPES[0], EntityType("unit", "tbl_units", "uuid")),
            ["entity_type_differs: unit (SEAD has tbl_units.uuid, the entity set has tbl_units.unit_uuid)"],
        ),
    ],
)
def test_coverage_of_tracked_entity_types(entity_types: tuple[EntityType, ...], expected: list[str]) -> None:
    assert lines(check_coverage(ENTITY_SET, sead(entity_types=entity_types), sims(*MATCHING))) == expected


def test_the_service_does_not_load_the_backfill_package() -> None:
    code = "import sys; import main; print(any(name.startswith('src.identity_backfill') for name in sys.modules))"

    result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)

    assert result.stdout.strip().splitlines()[-1] == "False"
