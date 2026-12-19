"""Tests the identity entity set: the loader, the generator and the committed file."""

import csv
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml

from src.identity_backfill.entity_set import ENTITY_SET_PATH, EntitySet, TrackedEntity, load_entity_set
from src.scripts.generate_identity_entity_set import build_entity_set, main, read_schema_columns, render_entity_set

CSV_FIELDS = ["table_schema", "table_name", "column_name", "data_type", "is_nullable", "is_pk"]

MODEL: dict[str, Any] = {
    "model": {"name": "Test Model", "version": "1.2.0"},
    "entities": {
        "site": {"role": "lookup", "target_table": "tbl_sites", "public_id": "site_id", "public_uuid": "site_uuid"},
        "dataset": {"role": "fact", "target_table": "tbl_datasets", "public_id": "dataset_id", "public_uuid": "dataset_uuid"},
        "site_note": {"role": "fact", "aggregate_parent": "site", "target_table": "tbl_site_notes", "public_id": "site_note_id"},
    },
}


def table_rows(table: str, name: str, **uuid_column: str) -> list[dict[str, str]]:
    """Return the schema reference rows for a table with one ID column and one UUID column."""
    common = {"table_schema": "public", "table_name": table}
    return [
        {**common, "column_name": f"{name}_id", "data_type": "integer", "is_nullable": "NO", "is_pk": "YES"},
        {**common, "column_name": f"{name}_uuid", "data_type": "uuid", "is_nullable": "NO", "is_pk": "NO", **uuid_column},
    ]


SITE_ROWS = table_rows("tbl_sites", "site")
DATASET_ROWS = table_rows("tbl_datasets", "dataset")


def write_columns(path: Path, rows: list[dict[str, str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    return path


def build(tmp_path: Path, model: dict[str, Any], rows: list[dict[str, str]]) -> EntitySet:
    return build_entity_set(model, read_schema_columns(write_columns(tmp_path / "columns.csv", rows)))


def test_generated_text_is_sorted_and_loads_as_the_same_entity_set(tmp_path: Path) -> None:
    entity_set = build(tmp_path, MODEL, SITE_ROWS + DATASET_ROWS)
    path = tmp_path / "entity_set.yml"
    path.write_text(render_entity_set(entity_set), encoding="utf-8")

    assert load_entity_set(path) == entity_set
    assert entity_set == EntitySet(
        model_name="Test Model",
        model_version="1.2.0",
        entities=(
            TrackedEntity("dataset", "tbl_datasets", "dataset_id", "dataset_uuid"),
            TrackedEntity("site", "tbl_sites", "site_id", "site_uuid"),
        ),
        without_table=(),
        untracked=("site_note",),
    )


@pytest.mark.parametrize(
    ("identity", "tracked"),
    [
        ({"role": "fact"}, True),
        ({"role": "lookup"}, True),
        ({"role": "classifier"}, True),
        ({"role": "bridge"}, False),
        ({"role": "fact", "aggregate_parent": "dataset"}, False),
        ({"role": "bridge", "identity_tracking": "tracked"}, True),
        ({"role": "bridge", "identity_tracking": "reconciled"}, True),
        ({"role": "fact", "identity_tracking": "derived"}, False),
        ({"role": "lookup", "identity_tracking": "child", "aggregate_parent": "dataset"}, False),
    ],
)
def test_identity_defaults_decide_which_entities_are_tracked(tmp_path: Path, identity: dict[str, str], tracked: bool) -> None:
    model = deepcopy(MODEL)
    model["entities"]["site"] = {"target_table": "tbl_sites", "public_id": "site_id", "public_uuid": "site_uuid", **identity}

    entity_set = build(tmp_path, model, SITE_ROWS + DATASET_ROWS)

    assert ("site" in {entity.entity_type for entity in entity_set.entities}) is tracked
    assert ("site" in entity_set.untracked) is not tracked


def test_tracked_entity_without_a_table_is_listed_separately(tmp_path: Path) -> None:
    model = deepcopy(MODEL)
    model["entities"]["element_group"] = {"role": "lookup", "public_id": "element_group_id"}

    entity_set = build(tmp_path, model, SITE_ROWS + DATASET_ROWS)

    assert entity_set.without_table == ("element_group",)
    assert "element_group" not in {entity.entity_type for entity in entity_set.entities}


@pytest.mark.parametrize(
    ("changes", "site_rows", "message"),
    [
        ({"public_uuid": None}, SITE_ROWS, "site: no public_uuid"),
        ({"role": None}, SITE_ROWS, "site: no identity"),
        ({"public_id": "place_id"}, SITE_ROWS, "site: ID column tbl_sites.place_id"),
        ({}, [], "site: ID column tbl_sites.site_id"),
        ({}, [SITE_ROWS[0], {**SITE_ROWS[1], "is_pk": "YES"}], "site: ID column tbl_sites.site_id"),
        ({}, SITE_ROWS[:1], "site: UUID column tbl_sites.site_uuid"),
        ({}, table_rows("tbl_sites", "site", data_type="text"), "site: UUID column tbl_sites.site_uuid"),
        ({}, table_rows("tbl_sites", "site", is_nullable="YES"), "site: UUID column tbl_sites.site_uuid"),
        ({}, table_rows("tbl_sites", "site", table_schema="other"), "site: UUID column tbl_sites.site_uuid"),
    ],
)
def test_generator_names_the_entity_that_does_not_fit_the_schema(
    tmp_path: Path, changes: dict[str, Any], site_rows: list[dict[str, str]], message: str
) -> None:
    model = deepcopy(MODEL)
    model["entities"]["site"].update(changes)

    with pytest.raises(ValueError, match=message):
        build(tmp_path, model, site_rows + DATASET_ROWS)


def test_generator_reports_every_entity_with_a_problem(tmp_path: Path) -> None:
    with pytest.raises(ValueError) as error:
        build(tmp_path, MODEL, SITE_ROWS[:1] + DATASET_ROWS[:1])

    assert "site: UUID column" in str(error.value)
    assert "dataset: UUID column" in str(error.value)


@pytest.fixture(name="arguments")
def fixture_arguments(tmp_path: Path) -> list[str]:
    """Write the two input files and return the command arguments, with the output in ``tmp_path``."""
    model = tmp_path / "model.yml"
    model.write_text(yaml.safe_dump(MODEL), encoding="utf-8")
    columns = write_columns(tmp_path / "columns.csv", SITE_ROWS + DATASET_ROWS)
    return ["--target-model", str(model), "--sead-columns", str(columns), "--output", str(tmp_path / "entity_set.yml")]


def test_check_passes_on_a_current_file(arguments: list[str], tmp_path: Path) -> None:
    assert main(arguments) == 0
    generated = (tmp_path / "entity_set.yml").read_text(encoding="utf-8")

    assert main([*arguments, "--check"]) == 0
    assert (tmp_path / "entity_set.yml").read_text(encoding="utf-8") == generated


def test_check_prints_a_diff_and_does_not_write(arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(arguments) == 0
    output = tmp_path / "entity_set.yml"
    changed = output.read_text(encoding="utf-8").replace("tbl_sites", "tbl_places")
    output.write_text(changed, encoding="utf-8")

    assert main([*arguments, "--check"]) == 1
    printed = capsys.readouterr().out
    assert "-  - {entity_type: site, table_name: tbl_places" in printed
    assert "+  - {entity_type: site, table_name: tbl_sites" in printed
    assert output.read_text(encoding="utf-8") == changed


def test_check_fails_on_a_missing_file(arguments: list[str], tmp_path: Path) -> None:
    assert main([*arguments, "--check"]) == 1
    assert not (tmp_path / "entity_set.yml").exists()


def test_failed_generation_leaves_the_file_unchanged(arguments: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "entity_set.yml"
    output.write_text("unchanged", encoding="utf-8")
    write_columns(tmp_path / "columns.csv", DATASET_ROWS)

    assert main(arguments) == 1
    assert "site: ID column" in capsys.readouterr().err
    assert output.read_text(encoding="utf-8") == "unchanged"


SITE_ENTRY = {"entity_type": "site", "table_name": "tbl_sites", "id_column": "site_id", "uuid_column": "site_uuid"}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"entities": [SITE_ENTRY, {**SITE_ENTRY, "table_name": "tbl_places"}]}, "entity type.*site"),
        ({"entities": [SITE_ENTRY, {**SITE_ENTRY, "entity_type": "place"}]}, "table.*tbl_sites"),
        ({"without_table": ["site"]}, "entity type.*site"),
        ({"untracked": ["note", "note"]}, "entity type.*note"),
    ],
)
def test_loader_refuses_duplicate_types_and_tables(tmp_path: Path, changes: dict[str, Any], message: str) -> None:
    content = {
        "target_model": {"name": "Test Model", "version": "1.2.0"},
        "entities": [SITE_ENTRY],
        "without_table": [],
        "untracked": [],
        **changes,
    }
    path = tmp_path / "entity_set.yml"
    path.write_text(yaml.safe_dump(content), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        load_entity_set(path)


def test_committed_entity_set_names_each_uuid_column_after_its_id_column() -> None:
    """SEAD names every UUID column after the ID column, so any other name is a mistake in the target model."""
    entity_set = load_entity_set(ENTITY_SET_PATH)

    assert entity_set.entities
    for entity in entity_set.entities:
        assert entity.id_column.endswith("_id"), entity
        assert entity.uuid_column == entity.id_column.removesuffix("_id") + "_uuid", entity
