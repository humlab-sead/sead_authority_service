"""Report differences between an identity policy and the identity entity set.

Checks config/identity_policy.yml from the repository, another file, or the policy that a
running service reports. Uses no database. Exit status: 0 clean, 1 findings, 2 could not run.
"""

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from src.identity_backfill.backfill import EXIT_CLEAN, EXIT_COULD_NOT_RUN, EXIT_FINDINGS, print_findings
from src.identity_backfill.entity_set import load_entity_set
from src.identity_backfill.policy_check import REPOSITORY_POLICY_PATH, check_policy, read_capabilities, read_policy_file


def main(argv: Sequence[str] | None = None) -> int:
    """Run the policy check and return its exit status."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--policy-file", type=Path, default=REPOSITORY_POLICY_PATH, help="Policy file to check")
    source.add_argument("--url", help="Base URL of a running service; its GET /identity/capabilities is checked")
    parser.add_argument(
        "--cutover-operations", action="store_true", help="Also report operations that differ from those decided for the cutover"
    )
    args = parser.parse_args(argv)

    try:
        entity_set = load_entity_set()
        policy = read_capabilities(args.url) if args.url else read_policy_file(args.policy_file)
        print(f"Checking {args.url or args.policy_file} against {entity_set.model_name} {entity_set.model_version}")
        findings = check_policy(policy, entity_set, cutover_operations=args.cutover_operations)
    except Exception as e:  # pylint: disable=broad-exception-caught
        print(f"Could not run: {e}", file=sys.stderr)
        return EXIT_COULD_NOT_RUN

    print_findings(findings)
    return EXIT_FINDINGS if findings else EXIT_CLEAN


if __name__ == "__main__":
    sys.exit(main())
