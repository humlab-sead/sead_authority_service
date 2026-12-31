"""Persist translation terms by their inputs."""

import asyncio
import fcntl
import hashlib
import json
import os
import tempfile
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from loguru import logger


class TranslationCacheTimeoutError(TimeoutError):
    """Raised when a translation cache operation exceeds the request deadline."""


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

        terms = await asyncio.to_thread(self._read_record, key)
        if terms is not None:
            self._memory_cache[key] = terms.copy()
        return terms

    def _read_record(self, key: str) -> list[str] | None:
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
        return terms.copy()

    async def set(self, inputs: TranslationCacheKey, terms: list[str], *, deadline: float | None = None) -> list[str]:
        """Persist the first usable terms and return the terms stored for these inputs."""
        if not self._valid_terms(terms):
            raise ValueError("Translation cache terms must contain one to three nonblank, trimmed strings.")
        key = self._cache_key(inputs)
        remaining = None if deadline is None else max(0.0, deadline - asyncio.get_running_loop().time())
        expires = None if remaining is None else time.monotonic() + remaining
        cancelled = threading.Event()
        try:
            stored = await asyncio.to_thread(self._store_first, key, terms.copy(), expires, cancelled)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        self._memory_cache[key] = stored.copy()
        return stored.copy()

    def _store_first(self, key: str, terms: list[str], expires: float | None, cancelled: threading.Event) -> list[str]:
        self._check_deadline(expires, cancelled)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        with (self.cache_dir / f"{key}.lock").open("a", encoding="utf-8") as lock:
            while True:
                self._check_deadline(expires, cancelled)
                try:
                    fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    time.sleep(min(0.01, max(0.0, expires - time.monotonic())) if expires is not None else 0.01)

            existing = self._read_record(key)
            self._check_deadline(expires, cancelled)
            if existing is not None:
                return existing
            self._write_record(key, terms, expires, cancelled)
            return terms

    def _write_record(self, key: str, terms: list[str], expires: float | None, cancelled: threading.Event) -> None:
        temporary_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.cache_dir, delete=False) as temporary:
                temporary_path = Path(temporary.name)
                json.dump({"version": self._version, "terms": terms}, temporary, ensure_ascii=False)
            self._check_deadline(expires, cancelled)
            os.replace(temporary_path, self.cache_dir / f"{key}.json")
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)

    @staticmethod
    def _check_deadline(expires: float | None, cancelled: threading.Event) -> None:
        if cancelled.is_set():
            raise asyncio.CancelledError()
        if expires is not None and time.monotonic() >= expires:
            raise TranslationCacheTimeoutError("Translation cache deadline expired.")
