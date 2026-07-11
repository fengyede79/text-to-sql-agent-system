"""V1.1 hardening bundle gate.

Runs all contract tests as gate checks. Exit 0 only when all pass.

Usage:
    uv run python -m training.semantic_plan.data.hardening.bundle_gate_v1_1
"""

from __future__ import annotations

import sys

from tests.semantic_plan.test_hardening_v1_1_bundle import (
    test_first_run_v1_1_bundle_counts_and_manifest,
    test_first_run_v1_1_dev_test_do_not_include_hardening_samples,
    test_first_run_v1_1_sft_records_are_schema_valid_and_isolated,
    test_hardening_outputs_respect_strict_enums,
    test_hardening_retrieval_queries_do_not_leak_sql_or_physical_schema,
    test_hardening_source_files_exist_with_expected_counts,
    test_hardening_source_records_are_approved_and_schema_valid,
)


CHECKS = [
    test_hardening_source_files_exist_with_expected_counts,
    test_hardening_source_records_are_approved_and_schema_valid,
    test_hardening_outputs_respect_strict_enums,
    test_hardening_retrieval_queries_do_not_leak_sql_or_physical_schema,
    test_first_run_v1_1_bundle_counts_and_manifest,
    test_first_run_v1_1_dev_test_do_not_include_hardening_samples,
    test_first_run_v1_1_sft_records_are_schema_valid_and_isolated,
]


def main() -> int:
    print("=== V1.1 Hardening Bundle Gate ===")
    failed: list[str] = []
    for check in CHECKS:
        try:
            check()
            print(f"[PASS] {check.__name__}")
        except Exception as exc:
            failed.append(check.__name__)
            print(f"[FAIL] {check.__name__}: {exc}")
    print(f"\nResults: {len(CHECKS) - len(failed)}/{len(CHECKS)} passed")
    if failed:
        print(f"Failed: {failed}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
