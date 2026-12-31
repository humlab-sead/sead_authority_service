"""Persist translation terms by their inputs."""

import hashlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from loguru import logger


@dataclass(frozen=True)
class TranslationCacheKey:  # pylint: disable=too-many-instance-attributes
    label: str
    source_language: str
    target_language: str
    entity_type: str
    instructions: str
    model_id: str
    hints: tuple[str, ...] | None
    options: dict[str, Any]


class TranslationCache:
    """Store ordered translation terms in memory and on disk."""

    _version = 1

    def __init__(self, cache_dir: str | Path = "cache/translations") -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._memory_cache: dict[str, list[str]] = {}

    def _cache_key(self, inputs: TranslationCacheKey) -> str:
        content = json.dumps(
            {"version": self._version, "inputs": asdict(inputs)},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        return hashlib.sha256(content.encode("utf-8")).hexdigest()

    @staticmethod
    def _valid_terms(terms: object) -> bool:
        return (
            isinstance(terms, list)
            and 1 <= len(terms) <= 3
            and all(isinstance(term, str) and bool(term) and term == term.strip() for term in terms)
        )

    async def get(self, inputs: TranslationCacheKey) -> list[str] | None:
        """Return cached terms, or None for a missing or invalid record."""
        key = self._cache_key(inputs)
        if key in self._memory_cache:
            return self._memory_cache[key].copy()

        cache_file = self.cache_dir / f"{key}.json"
        try:
            data = json.loads(cache_file.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return None
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            logger.warning("Ignoring malformed translation cache entry {}.", cache_file.name)
            return None
        if not isinstance(data, dict) or data.get("version") != self._version or not self._valid_terms(data.get("terms")):
            logger.warning("Ignoring invalid translation cache entry {}.", cache_file.name)
            return None
        terms: list[str] = data["terms"]
        self._memory_cache[key] = terms.copy()
        return terms.copy()

    async def set(self, inputs: TranslationCacheKey, terms: list[str]) -> None:
        """Atomically persist usable terms before updating the memory cache."""
        if not self._valid_terms(terms):
            raise ValueError("Translation cache terms must contain one to three nonblank, trimmed strings.")
        key = self._cache_key(inputs)
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache_dir, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                json.dump({"version": self._version, "terms": terms}, temporary, ensure_ascii=False)
            os.replace(temporary_path, self.cache_dir / f"{key}.json")
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
        self._memory_cache[key] = terms.copy()
