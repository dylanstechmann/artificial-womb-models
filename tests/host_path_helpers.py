"""Shared host-path leakage assertion helper for bundle and benchmark test suites."""
from __future__ import annotations

import json
import unittest
from pathlib import Path


def assert_no_host_path_leak(
    test_case: unittest.TestCase,
    raw: bytes,
    *paths: Path,
    label: str = "",
) -> None:
    """Assert that raw bundle bytes never leak any host path (raw, POSIX, or JSON-escaped)."""
    for path in paths:
        candidates = {str(path), path.as_posix()}
        try:
            resolved = path.resolve()
            candidates.add(str(resolved))
            candidates.add(resolved.as_posix())
        except OSError:
            pass
        for text in candidates:
            if not text:
                continue
            test_case.assertNotIn(text.encode("utf-8"), raw, f"host path leaked ({label}): {text}")
            json_escaped = json.dumps(text)[1:-1]
            test_case.assertNotIn(
                json_escaped.encode("utf-8"),
                raw,
                f"JSON-escaped host path leaked ({label}): {json_escaped}",
            )
