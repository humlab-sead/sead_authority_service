"""Loads the identity entity set: the SEAD tables whose rows have a SIMS identity.

The file ``entity_set.yml`` is generated from the Shape Shifter target model by
``src/scripts/generate_identity_entity_set.py``. Do not edit it by hand.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import yaml

ENTITY_SET_PATH = Path(__file__).with_name("entity_set.yml")


@dataclass(frozen=True, slots=True)
class TrackedEntity:
    """One entity type with a SIMS identity, and the SEAD table and columns that hold its rows."""

    entity_type: str
    table_name: str
    id_column: str
    uuid_column: str


@dataclass(frozen=True, slots=True)
class EntitySet:
    """All target model entities, divided by whether SIMS tracks their rows.

    ``entities`` are tracked and have a table. ``without_table`` are tracked but have no
    table in SEAD. ``untracked`` are child and derived entities, which have no SIMS identity.
    """

    model_name: str
    model_version: str
    entities: tuple[TrackedEntity, ...]
    without_table: tuple[str, ...]
    untracked: tuple[str, ...]

    def __post_init__(self) -> None:
        """Raise ``ValueError`` when an entity type or a table is listed more than once."""
        entity_types = [entity.entity_type for entity in self.entities]
        _refuse_duplicates("entity type", [*entity_types, *self.without_table, *self.untracked])
        _refuse_duplicates("table", [entity.table_name for entity in self.entities])


def _refuse_duplicates(kind: str, names: Iterable[str]) -> None:
    duplicates = sorted(name for name, count in Counter(names).items() if count > 1)
    if duplicates:
        raise ValueError(f"Entity set lists the same {kind} more than once: {', '.join(duplicates)}")


def load_entity_set(path: Path = ENTITY_SET_PATH) -> EntitySet:
    """Read an entity set file. Raises ``ValueError`` for duplicate entity types or tables."""
    content = yaml.safe_load(path.read_text(encoding="utf-8"))
    return EntitySet(
        model_name=content["target_model"]["name"],
        model_version=content["target_model"]["version"],
        entities=tuple(TrackedEntity(**entry) for entry in content["entities"]),
        without_table=tuple(content["without_table"]),
        untracked=tuple(content["untracked"]),
    )
