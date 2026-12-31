import asyncio
import fcntl
import hashlib
import json
import sys
from dataclasses import asdict, replace
from pathlib import Path
from unittest.mock import patch

import pytest

from src.llm.translation.cache import TranslationCache, TranslationCacheKey, TranslationCacheTimeoutError


@pytest.fixture(name="inputs")
def _inputs() -> TranslationCacheKey:
    return TranslationCacheKey(
        label="härd",
        source_language="sv",
        target_language="en",
        entity_type="feature_type",
        instructions="translate archaeological features",
        model_id="listed",
        hints=("Hearth", "Pit"),
        options={"temperature": 0.1, "max_tokens": 4096, "stream": False},
    )


@pytest.mark.asyncio
async def test_terms_persist_and_are_copied(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    first = TranslationCache(tmp_path)
    await first.set(inputs, ["hearth", "fireplace"])
    second = TranslationCache(tmp_path)
    result = await second.get(inputs)
    assert result == ["hearth", "fireplace"]
    assert result is not None
    result.append("changed")
    assert await second.get(inputs) == ["hearth", "fireplace"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("label", "Härd"),
        ("source_language", "de"),
        ("target_language", "fr"),
        ("entity_type", "site_type"),
        ("instructions", "other context"),
        ("model_id", "other-model"),
        ("hints", None),
        ("hints", ()),
        ("hints", ("Pit", "Hearth")),
        ("options", {"temperature": 0.2, "max_tokens": 4096, "stream": False}),
    ],
)
async def test_each_input_changes_the_cache_key(tmp_path: Path, inputs: TranslationCacheKey, field: str, value: object) -> None:
    cache = TranslationCache(tmp_path)
    await cache.set(inputs, ["hearth"])
    assert await cache.get(replace(inputs, **{field: value})) is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "content", ["{invalid", "[]", '{"translation":"hearth"}', '{"version":1,"terms":[]}', '{"version":1,"terms":[" "]}']
)
async def test_invalid_and_legacy_records_are_misses(tmp_path: Path, inputs: TranslationCacheKey, content: str) -> None:
    cache = TranslationCache(tmp_path)
    key = cache._cache_key(inputs)  # pylint: disable=protected-access
    (tmp_path / f"{key}.json").write_text(content, encoding="utf-8")
    assert await cache.get(inputs) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("terms", [[], [""], ["  "], [" padded "], ["one", "two", "three", "four"]])
async def test_unusable_terms_are_not_stored(tmp_path: Path, inputs: TranslationCacheKey, terms: list[str]) -> None:
    cache = TranslationCache(tmp_path)
    with pytest.raises(ValueError):
        await cache.set(inputs, terms)
    assert await cache.get(inputs) is None


@pytest.mark.asyncio
async def test_failed_atomic_write_does_not_update_memory(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    cache = TranslationCache(tmp_path)
    with patch("src.llm.translation.cache.os.replace", side_effect=PermissionError("read-only")):
        with pytest.raises(PermissionError):
            await cache.set(inputs, ["hearth"])
    assert await cache.get(inputs) is None
    assert not list(tmp_path.glob("*.json"))
    assert not list(tmp_path.glob("tmp*"))


@pytest.mark.asyncio
async def test_old_file_name_is_not_used(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    old_key = hashlib.md5(f"{inputs.label}:{inputs.target_language}".encode()).hexdigest()
    (tmp_path / f"{old_key}.json").write_text(json.dumps({"text": "härd", "target_lang": "en", "translation": "hearth"}))
    assert await TranslationCache(tmp_path).get(inputs) is None


@pytest.mark.asyncio
async def test_concurrent_processes_return_the_first_persisted_value(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    script = r"""
import asyncio
import json
import sys
import time
import src.llm.translation.cache as cache_module
from src.llm.translation.cache import TranslationCache, TranslationCacheKey

replace_file = cache_module.os.replace
def slow_replace(source, target):
    time.sleep(0.15)
    replace_file(source, target)
cache_module.os.replace = slow_replace
sys.stdin.readline()
key = TranslationCacheKey(**json.loads(sys.argv[2]))
print(json.dumps(asyncio.run(TranslationCache(sys.argv[1]).set(key, [sys.argv[3]]))))
"""
    processes = []
    try:
        for term in ("first", "second"):
            processes.append(
                await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-c",
                    script,
                    str(tmp_path),
                    json.dumps(asdict(inputs)),
                    term,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            )
        outputs = await asyncio.wait_for(asyncio.gather(*(process.communicate(b"\n") for process in processes)), timeout=10)
        for process, (_, stderr) in zip(processes, outputs):
            assert process.returncode == 0, stderr.decode()
        stored = [json.loads(stdout) for stdout, _ in outputs]
        assert stored[0] == stored[1]
        assert await TranslationCache(tmp_path).get(inputs) == stored[0]
    finally:
        for process in processes:
            if process.returncode is None:
                process.kill()
                await process.wait()


@pytest.mark.asyncio
async def test_lock_wait_respects_deadline_without_blocking_other_keys(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    cache = TranslationCache(tmp_path)
    key = cache._cache_key(inputs)  # pylint: disable=protected-access
    with (tmp_path / f"{key}.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        deadline = asyncio.get_running_loop().time() + 0.05
        with pytest.raises(TranslationCacheTimeoutError):
            await asyncio.wait_for(cache.set(inputs, ["blocked"], deadline=deadline), timeout=1)
        assert await asyncio.wait_for(cache.set(replace(inputs, label="other"), ["other"]), timeout=1) == ["other"]
    assert await cache.set(inputs, ["hearth"]) == ["hearth"]


@pytest.mark.asyncio
async def test_invalid_record_can_be_replaced_without_overwriting_the_repair(tmp_path: Path, inputs: TranslationCacheKey) -> None:
    first = TranslationCache(tmp_path)
    key = first._cache_key(inputs)  # pylint: disable=protected-access
    (tmp_path / f"{key}.json").write_text("{invalid", encoding="utf-8")
    assert await first.set(inputs, ["hearth"]) == ["hearth"]
    assert await TranslationCache(tmp_path).set(inputs, ["other"]) == ["hearth"]
