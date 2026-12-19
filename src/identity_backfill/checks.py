"""Compares what was read from SEAD with what was read from SIMS.

The functions use no database connection. Each returns a list of findings.
"""

from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

from src.identity.types import TrackedIdentityState
from src.identity_backfill.entity_set import EntitySet
from src.identity_backfill.sead_state import ENTITY_TYPES_TABLE, SeadState
from src.identity_backfill.sims_state import Identity, SimsState

MAX_IDS = 20
RESERVED_SITE_IDS = range(4235, 5532)
UNFINISHED_STATES = (TrackedIdentityState.ALLOCATED, TrackedIdentityState.PENDING_MATERIALIZATION)


@dataclass(frozen=True, slots=True)
class Finding:
    """One problem, or one piece of information, about an entity type or a table.

    ``ids`` holds at most 20 IDs or UUIDs; ``total`` is the number of rows concerned.
    """

    code: str
    subject: str
    ids: tuple[Any, ...] = ()
    total: int = 0
    detail: str = ""
    informational: bool = False

    def describe(self) -> str:
        """Returns the finding as one line of text."""
        text = f"{'info ' if self.informational else ''}{self.code}: {self.subject}"
        if self.detail:
            text += f" ({self.detail})"
        if self.total:
            shown = [str(value) for value in self.ids]
            if self.total > len(shown):
                shown.append("...")
            text += f": {self.total} [{', '.join(shown)}]"
        return text


def _finding(code: str, subject: str, ids: Sequence[Any], detail: str = "") -> Finding:
    return Finding(code, subject, ids=tuple(sorted(ids)[:MAX_IDS]), total=len(ids), detail=detail)


def _grouped(code: str, ids_by_subject: dict[str, list[Any]]) -> list[Finding]:
    return [_finding(code, subject, ids) for subject, ids in sorted(ids_by_subject.items())]


def _identities_by_key(sims: SimsState) -> dict[tuple[str, int], list[Identity]]:
    identities: dict[tuple[str, int], list[Identity]] = defaultdict(list)
    for identity in sims.identities:
        if identity.aggregate_id is not None:
            identities[(identity.entity_type, identity.aggregate_id)].append(identity)
    return identities


def _missing_objects(sead: SeadState) -> list[Finding]:
    names = [(rows.entity.entity_type, name) for rows in sead.entities for name in rows.missing]
    names += [(name.split(".")[0], name) for name in sead.missing_record_tables]
    return [Finding("missing_column" if "." in name else "missing_table", subject, detail=name) for subject, name in names]


def check_preconditions(sead: SeadState) -> list[Finding]:
    """Returns what must be fixed in SEAD before the backfill can run."""
    findings = _missing_objects(sead)

    reserved = [row_id for rows in sead.entities if rows.entity.entity_type == "site" for row_id, _ in rows.rows]
    if reserved := [row_id for row_id in reserved if row_id in RESERVED_SITE_IDS]:
        findings.append(_finding("reserved_site_id", "site", reserved))

    uuid_count = Counter(uuid for rows in sead.entities for _, uuid in rows.rows if uuid is not None)
    without_uuid: dict[str, list[int]] = defaultdict(list)
    shared: dict[str, list[int]] = defaultdict(list)
    for rows in sead.entities:
        if not rows.is_complete:
            continue
        for row_id, uuid in rows.rows:
            if uuid is None:
                without_uuid[rows.entity.entity_type].append(row_id)
            elif uuid_count[uuid] > 1:
                shared[rows.entity.entity_type].append(row_id)
    findings += _grouped("missing_uuid", without_uuid) + _grouped("shared_uuid", shared)

    for rows in sead.entities:
        findings += [
            Finding("column_default", rows.entity.entity_type, detail=f"{rows.entity.table_name}.{column}") for column in rows.defaulted
        ]

    for sequence in sead.sequences:
        if sequence.highest is None and sequence.next_value != 1:
            detail = f"{sequence.sequence_name} returns {sequence.next_value} next, the table is empty"
            findings.append(Finding("sequence_not_reset", sequence.table_name, detail=detail))
        elif sequence.highest is not None and sequence.next_value <= sequence.highest:
            detail = f"{sequence.sequence_name} returns {sequence.next_value} next, the highest ID is {sequence.highest}"
            findings.append(Finding("sequence_behind", sequence.table_name, detail=detail))
    return findings


def check_conflicts(sead: SeadState, sims: SimsState) -> list[Finding]:
    """Returns the SEAD rows that disagree with an identity that SIMS already has."""
    by_key = _identities_by_key(sims)
    by_uuid = {identity.uuid: identity for identity in sims.identities}
    found: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))

    for rows in sead.entities:
        entity_type = rows.entity.entity_type
        for row_id, uuid in rows.rows:
            identities = by_key.get((entity_type, row_id), [])
            owner = by_uuid.get(uuid) if uuid is not None else None
            if owner is not None and (owner.entity_type, owner.aggregate_id) != (entity_type, row_id):
                found["uuid_used_elsewhere"][entity_type].append(row_id)
            if len(identities) > 1:
                found["multiple_identities"][entity_type].append(row_id)
                continue
            if not identities:
                continue
            [identity] = identities
            if uuid is not None and identity.uuid != uuid:
                found["uuid_mismatch"][entity_type].append(row_id)
            if identity.state == TrackedIdentityState.INVALIDATED:
                found["invalidated_identity"][entity_type].append(row_id)
            elif identity.state in UNFINISHED_STATES:
                found["unfinished_identity"][entity_type].append(row_id)

    return [finding for code, ids_by_subject in sorted(found.items()) for finding in _grouped(code, ids_by_subject)]


def _row_findings(sead: SeadState, by_key: dict[tuple[str, int], list[Identity]]) -> list[Finding]:
    found: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for rows in sead.entities:
        entity_type = rows.entity.entity_type
        for row_id, uuid in rows.rows:
            identities = by_key.get((entity_type, row_id), [])
            if len(identities) != 1:
                found["multiple_identities" if identities else "missing_identity"][entity_type].append(row_id)
            elif rows.is_complete and identities[0].uuid != uuid:
                found["uuid_mismatch"][entity_type].append(row_id)
    return [finding for code, ids_by_subject in sorted(found.items()) for finding in _grouped(code, ids_by_subject)]


def highest_ids(sead: SeadState, sims: SimsState) -> dict[str, int]:
    """Returns the highest ID in the SEAD table or in SIMS for each entity type that has one."""
    highest: dict[str, int] = {}
    pairs: Iterable[tuple[str, int]] = [(rows.entity.entity_type, row_id) for rows in sead.entities for row_id, _ in rows.rows]
    pairs = [*pairs, *_identities_by_key(sims)]
    for entity_type, row_id in pairs:
        highest[entity_type] = max(row_id, highest.get(entity_type, row_id))
    return highest


def _allocator_findings(sead: SeadState, sims: SimsState) -> list[Finding]:
    highest = highest_ids(sead, sims)
    findings: list[Finding] = []
    for rows in sead.entities:
        entity_type = rows.entity.entity_type
        next_id = sims.allocators.get(entity_type)
        if next_id is None:
            findings.append(Finding("allocator_missing", entity_type))
        elif entity_type in highest and next_id <= highest[entity_type]:
            detail = f"next ID {next_id} is not above the highest ID {highest[entity_type]}"
            findings.append(Finding("allocator_behind", entity_type, detail=detail))
    return findings


def _record_findings(sead: SeadState) -> list[Finding]:
    uuids = {rows.entity.entity_type: {uuid for _, uuid in rows.rows} for rows in sead.entities if rows.is_complete}
    missing: dict[str, list[Any]] = defaultdict(list)
    for entity_type, uuid in sead.records:
        if entity_type in uuids and uuid not in uuids[entity_type]:
            missing[entity_type].append(uuid)
    return _grouped("recorded_uuid_missing", missing)


def _entity_type_findings(entity_set: EntitySet, sead: SeadState) -> list[Finding]:
    if any(name.split(".")[0] == ENTITY_TYPES_TABLE for name in sead.missing_record_tables):
        return []
    expected = {entity.entity_type: f"{entity.table_name}.{entity.uuid_column}" for entity in entity_set.entities}
    recorded = {row.entity_type: f"{row.table_name}.{row.uuid_column}" for row in sead.entity_types}
    findings = [Finding("entity_type_missing", name, detail=expected[name]) for name in sorted(expected.keys() - recorded.keys())]
    findings += [Finding("entity_type_extra", name, detail=recorded[name]) for name in sorted(recorded.keys() - expected.keys())]
    findings += [
        Finding("entity_type_differs", name, detail=f"SEAD has {recorded[name]}, the entity set has {expected[name]}")
        for name in sorted(expected.keys() & recorded.keys())
        if expected[name] != recorded[name]
    ]
    return findings


def _sims_only_findings(sead: SeadState, sims: SimsState) -> list[Finding]:
    rows_in_sead = {(rows.entity.entity_type, row_id) for rows in sead.entities for row_id, _ in rows.rows}
    ids: dict[str, list[int | None]] = defaultdict(list)
    for identity in sims.identities:
        if (identity.entity_type, identity.aggregate_id) not in rows_in_sead:
            ids[identity.entity_type].append(identity.aggregate_id)
    findings: list[Finding] = []
    for entity_type, values in sorted(ids.items()):
        known = tuple(sorted(value for value in values if value is not None)[:MAX_IDS])
        findings.append(Finding("sims_only", entity_type, ids=known, total=len(values), informational=True))
    return findings


def check_coverage(entity_set: EntitySet, sead: SeadState, sims: SimsState) -> list[Finding]:
    """Returns every difference between SEAD and SIMS. Does not look at identity lifecycle states.

    Identities without a SEAD row are returned as information, because SIMS allocates IDs before
    SEAD has the rows.
    """
    return [
        *_missing_objects(sead),
        *_row_findings(sead, _identities_by_key(sims)),
        *_allocator_findings(sead, sims),
        *_record_findings(sead),
        *_entity_type_findings(entity_set, sead),
        *_sims_only_findings(sead, sims),
    ]
