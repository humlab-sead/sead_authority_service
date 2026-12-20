"""Generate the identity entity set from the target model and the SEAD schema reference.

Reads both files from a Shape Shifter checkout and writes ``src/identity_backfill/entity_set.yml``.
With ``--check`` it writes nothing, and exits with status 1 and a diff when the file is out of date.
"""

import argparse
import csv
import difflib
import sys
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

import yaml

from src.identity_backfill.entity_set import ENTITY_SET_PATH, EntitySet, TrackedEntity

SHAPE_SHIFTER_ROOT = Path(__file__).resolve().parents[3] / "sead_shape_shifter"
DEFAULT_TARGET_MODEL = SHAPE_SHIFTER_ROOT / "resources/target_models/sead_standard_model.yml"
DEFAULT_SEAD_COLUMNS = SHAPE_SHIFTER_ROOT / "docs/sead/columns.csv"

TRACKED = {"tracked", "reconciled"}
UNTRACKED = {"child", "derived"}
IDENTITY_BY_ROLE = {"fact": "tracked", "lookup": "reconciled", "classifier": "reconciled", "bridge": "derived"}

HEADER = """\
# Generated from the Shape Shifter target model and SEAD schema reference. Do not edit.
# Run `make generate-identity-entity-set` to update it.
"""

SchemaColumns = dict[str, dict[str, dict[str, str]]]
"""Schema reference rows by table name and column name."""


def read_schema_columns(path: Path) -> SchemaColumns:
    """Read the columns of schema ``public`` from the SEAD schema reference, ``columns.csv``."""
    columns: SchemaColumns = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["table_schema"] == "public":
                columns[row["table_name"]][row["column_name"]] = row
    return dict(columns)


def resolve_identity_tracking(definition: dict[str, Any]) -> str | None:
    """Return the declared identity tracking of a target model entity, or its default.

    Follows ``resolve_effective_identity`` in Shape Shifter: an entity with an aggregate
    parent is a child, and the role decides for other entities.
    """
    if definition.get("identity_tracking"):
        return definition["identity_tracking"]
    if definition.get("aggregate_parent"):
        return "child"
    return IDENTITY_BY_ROLE.get(definition.get("role") or "")


def find_problems(definition: dict[str, Any], columns: SchemaColumns) -> list[str]:
    """Return what is wrong with the table and columns of one tracked entity."""
    table: str = definition["target_table"]
    id_column: str | None = definition.get("public_id")
    uuid_column: str | None = definition.get("public_uuid")
    table_columns = columns.get(table, {})
    problems: list[str] = []

    if [name for name, column in table_columns.items() if column["is_pk"] == "YES"] != [id_column]:
        problems.append(f"ID column {table}.{id_column} is not the only primary key column of the table")
    if not uuid_column:
        problems.append("no public_uuid in the target model")
    else:
        column = table_columns.get(uuid_column)
        if column is None or column["data_type"] != "uuid" or column["is_nullable"] != "NO":
            problems.append(f"UUID column {table}.{uuid_column} is missing or is not a NOT NULL uuid")
    return problems


def build_entity_set(model: dict[str, Any], columns: SchemaColumns) -> EntitySet:
    """Divide the target model entities into tracked, tracked without a table, and untracked.

    Raises ``ValueError`` that names every entity that has no identity setting or does not
    fit the schema reference.
    """
    entities: list[TrackedEntity] = []
    without_table: list[str] = []
    untracked: list[str] = []
    problems: list[str] = []

    for name, definition in sorted(model["entities"].items()):
        identity_tracking = resolve_identity_tracking(definition)
        if identity_tracking in UNTRACKED:
            untracked.append(name)
        elif identity_tracking not in TRACKED:
            problems.append(f"{name}: no identity follows from its settings (identity_tracking is {identity_tracking!r})")
        elif not definition.get("target_table"):
            without_table.append(name)
        elif entity_problems := find_problems(definition, columns):
            problems.extend(f"{name}: {problem}" for problem in entity_problems)
        else:
            entities.append(TrackedEntity(name, definition["target_table"], definition["public_id"], definition["public_uuid"]))

    if problems:
        raise ValueError("The target model does not fit the SEAD schema reference:\n" + "\n".join(problems))

    return EntitySet(
        model_name=model["model"]["name"],
        model_version=model["model"]["version"],
        entities=tuple(entities),
        without_table=tuple(without_table),
        untracked=tuple(untracked),
    )


def _inline(value: Any) -> str:
    return yaml.safe_dump(value, default_flow_style=True, sort_keys=False, width=sys.maxsize).strip()


def render_entity_set(entity_set: EntitySet) -> str:
    """Return the text of the entity set file, with one line for each entity."""
    lines = [
        f"target_model: {_inline({'name': entity_set.model_name, 'version': entity_set.model_version})}",
        "# Entities with a SIMS identity and a table in SEAD.",
        "entities:",
        *(f"  - {_inline(asdict(entity))}" for entity in entity_set.entities),
        "# Entities with a SIMS identity but no table in SEAD.",
        f"without_table: {_inline(list(entity_set.without_table))}",
        "# Child and derived entities, which have no SIMS identity.",
        "untracked:" if entity_set.untracked else "untracked: []",
        *(f"  - {name}" for name in entity_set.untracked),
    ]
    return HEADER + "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Write or check the entity set file. Return 0 on success, or 1 for a difference or an unusable model."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-model", type=Path, default=DEFAULT_TARGET_MODEL)
    parser.add_argument("--sead-columns", type=Path, default=DEFAULT_SEAD_COLUMNS)
    parser.add_argument("--output", type=Path, default=ENTITY_SET_PATH)
    parser.add_argument("--check", action="store_true", help="Write nothing; fail with a diff if the file is out of date")
    args = parser.parse_args(argv)
    for path in (args.target_model, args.sead_columns):
        if not path.is_file():
            parser.error(f"File not found: {path}; pass --target-model and --sead-columns with files from Shape Shifter")

    model = yaml.safe_load(args.target_model.read_text(encoding="utf-8"))
    try:
        entity_set = build_entity_set(model, read_schema_columns(args.sead_columns))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    rendered = render_entity_set(entity_set)

    if args.check:
        current = args.output.read_text(encoding="utf-8") if args.output.is_file() else ""
        if current != rendered:
            print(f"Entity set is out of date: {args.output}")
            print("".join(difflib.unified_diff(current.splitlines(True), rendered.splitlines(True), "committed", "generated")), end="")
            return 1
        print(f"Entity set is current: {args.output}")
        return 0

    args.output.write_text(rendered, encoding="utf-8")
    print(
        f"Generated {args.output} from target model {entity_set.model_version}: {len(entity_set.entities)} entities, "
        f"{len(entity_set.without_table)} without a table, {len(entity_set.untracked)} untracked"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
