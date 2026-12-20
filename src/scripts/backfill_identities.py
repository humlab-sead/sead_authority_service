"""Register every existing SEAD row in SIMS and set up the ID allocators.

Reads SEAD and writes the identity database, using the configured connections. Without
``--execute`` it does all the work and then rolls it back. Exit status: 0 clean, 1 findings
(nothing was written), 2 could not run.

The SEAD role must be able to lock the tables of the entity set, which needs write privileges
on them. Nothing is written to SEAD.
"""

import argparse
import asyncio
import sys
import time
from collections.abc import Sequence

from src.identity_backfill.backfill import EXIT_CLEAN, EXIT_FINDINGS, has_problems, print_findings, run_backfill, run_command
from src.identity_backfill.entity_set import load_entity_set


async def _backfill(execute: bool) -> int:
    started = time.monotonic()
    result = await run_backfill(load_entity_set(), execute=execute)

    if result.added:
        print("Entity type: rows added, rows skipped")
        for entity_type, added in result.added.items():
            print(f"  {entity_type}: {added}, {result.skipped[entity_type]}")
        print(f"  total: {sum(result.added.values())}, {sum(result.skipped.values())}")
    print_findings(result.findings)
    print(f"Run time: {time.monotonic() - started:.1f} s")

    if has_problems(result.findings):
        print("Nothing was written.")
        return EXIT_FINDINGS
    print("Committed." if result.committed else "Trial run: rolled back, nothing was written. Use --execute to write.")
    if result.sead_error:
        print(f"Warning: the SEAD connection failed after the identities were committed: {result.sead_error}")
        print("Run check_identity_coverage to confirm that SEAD and SIMS agree.")
    return EXIT_CLEAN


def main(argv: Sequence[str] | None = None) -> int:
    """Run the backfill and return its exit status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--execute", action="store_true", help="Commit the identities and allocators")
    args = parser.parse_args(argv)
    return asyncio.run(run_command(lambda: _backfill(args.execute)))


if __name__ == "__main__":
    sys.exit(main())
