#!/usr/bin/env python3
"""Normalize a user-downloaded NHS England aggregate CSV."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.nhs_data import NHSDataError, normalize_nhs_csv, write_normalized_csv


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Normalize an already-downloaded public NHS England aggregate CSV. "
            "This command does not download data."
        )
    )
    parser.add_argument("--dataset-kind", choices=("beds", "workforce"), required=True)
    parser.add_argument("--input", type=Path, required=True, help="Path to source CSV")
    parser.add_argument("--output", type=Path, required=True, help="Path for normalized CSV")
    parser.add_argument("--dataset-name", help="Optional dataset label")
    parser.add_argument(
        "--release-date",
        default="unknown",
        help="Source publication/release date, such as 2026-11-28",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8-sig",
        help="Input encoding (default: utf-8-sig; try cp1252 for a legacy CSV)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    try:
        result = normalize_nhs_csv(
            args.input,
            dataset_kind=args.dataset_kind,
            dataset_name=args.dataset_name,
            release_date=args.release_date,
            encoding=args.encoding,
        )
        output = write_normalized_csv(result, args.output)
    except NHSDataError as exc:
        print(f"Import failed: {exc}", file=sys.stderr)
        return 2

    summary = result.summary()
    summary["output_file"] = str(output)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
