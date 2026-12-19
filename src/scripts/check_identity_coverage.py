"""Report differences between SEAD and SIMS. Writes to neither database.

Needs only read access to both. Exit status: 0 clean, 1 findings, 2 could not run.
SIMS identities without a SEAD row are listed as information and do not change the status.
"""

import argparse
import asyncio
import sys
from collections.abc import Sequence

from src.identity_backfill.backfill import EXIT_CLEAN, EXIT_FINDINGS, has_problems, print_findings, run_command, run_coverage
from src.identity_backfill.entity_set import load_entity_set


async def _check() -> int:
    findings = await run_coverage(load_entity_set())
    print_findings(findings)
    return EXIT_FINDINGS if has_problems(findings) else EXIT_CLEAN


def main(argv: Sequence[str] | None = None) -> int:
    """Run the coverage check and return its exit status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args(argv)
    return asyncio.run(run_command(_check))


if __name__ == "__main__":
    sys.exit(main())
