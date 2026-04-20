#!/usr/bin/env python3
"""
Build a curated memberships import payload from email_intelligence subscriptions.

This script does not call the API directly. It produces a JSON payload that can be
posted to /memberships/api/memberships/import/gmail/bulk and prints an audit summary.
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable


BASE_DIR = Path(__file__).resolve().parents[2]
DEFAULT_DB = BASE_DIR / "data" / "email_intelligence.db"
DEFAULT_LOG_DIR = BASE_DIR / "data" / "logs"


@dataclass
class Candidate:
    service_name: str
    category: str
    cost_amount: float
    cost_frequency: str
    detection_confidence: float
    hits: int
    normalized_key: str

    def to_import_row(self, batch_id: str) -> dict:
        # Keep payload fields aligned with memberships bulk import endpoint.
        return {
            "service_name": self.service_name,
            "category": self.category or "other",
            "cost_amount": self.cost_amount if self.cost_amount is not None else 0.0,
            "cost_frequency": self.cost_frequency or "monthly",
            "status": "active",
            "notes": (
                f"gmail-auto batch {batch_id}; "
                f"confidence={self.detection_confidence:.3f}; "
                f"hits={self.hits}"
            ),
            "tags": f"gmail-import,batch:{batch_id},auto",
        }


def normalize_terms(raw: Iterable[str]) -> set[str]:
    return {t.strip().lower() for t in raw if t and t.strip()}


def fetch_candidates(
    db_path: Path,
    min_confidence: float,
    limit: int | None,
) -> list[Candidate]:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        query = """
            WITH existing AS (
                SELECT LOWER(TRIM(service_name)) AS k
                FROM manual_memberships
                WHERE service_name IS NOT NULL AND TRIM(service_name) <> ''
            ),
            ranked AS (
                SELECT
                    s.service_name,
                    COALESCE(s.category, 'other') AS category,
                    COALESCE(s.cost_amount, 0.0) AS cost_amount,
                    COALESCE(s.cost_frequency, 'monthly') AS cost_frequency,
                    COALESCE(s.detection_confidence, 0.0) AS detection_confidence,
                    LOWER(TRIM(s.service_name)) AS k,
                    COUNT(*) OVER (PARTITION BY LOWER(TRIM(s.service_name))) AS hits,
                    ROW_NUMBER() OVER (
                        PARTITION BY LOWER(TRIM(s.service_name))
                        ORDER BY s.detection_confidence DESC, s.created_at DESC, s.id DESC
                    ) AS rn
                FROM subscriptions s
                WHERE s.service_name IS NOT NULL AND TRIM(s.service_name) <> ''
            )
            SELECT
                service_name,
                category,
                cost_amount,
                cost_frequency,
                detection_confidence,
                hits,
                k AS normalized_key
            FROM ranked
            WHERE rn = 1
              AND detection_confidence >= ?
              AND normalized_key NOT IN (SELECT k FROM existing)
            ORDER BY detection_confidence DESC, hits DESC, service_name ASC
        """
        if limit and limit > 0:
            query += " LIMIT ?"
            rows = conn.execute(query, (min_confidence, limit)).fetchall()
        else:
            rows = conn.execute(query, (min_confidence,)).fetchall()

        return [
            Candidate(
                service_name=row["service_name"],
                category=row["category"],
                cost_amount=float(row["cost_amount"] or 0.0),
                cost_frequency=row["cost_frequency"] or "monthly",
                detection_confidence=float(row["detection_confidence"] or 0.0),
                hits=int(row["hits"] or 1),
                normalized_key=row["normalized_key"],
            )
            for row in rows
        ]
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build memberships bulk import payload from detected subscriptions."
    )
    parser.add_argument(
        "--db",
        default=str(DEFAULT_DB),
        help=f"Path to email intelligence DB (default: {DEFAULT_DB})",
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.85,
        help="Minimum detection confidence to include (default: 0.85)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional limit on number of candidate services",
    )
    parser.add_argument(
        "--exclude",
        default="google play,google play subscription",
        help="Comma-separated normalized service names to exclude",
    )
    parser.add_argument(
        "--output",
        default="",
        help="Output JSON path. Default: data/logs/memberships_import_batch_<timestamp>.json",
    )
    parser.add_argument(
        "--batch-id",
        default="",
        help="Optional batch id label. Default: YYYYMMDD-HHMMSS",
    )
    args = parser.parse_args()

    db_path = Path(args.db).resolve()
    if not db_path.exists():
        raise FileNotFoundError(f"DB not found: {db_path}")

    batch_id = args.batch_id or datetime.now().strftime("%Y%m%d-%H%M%S")
    output_path = Path(args.output).resolve() if args.output else (
        DEFAULT_LOG_DIR / f"memberships_import_batch_{batch_id}.json"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)

    exclusions = normalize_terms(args.exclude.split(","))
    candidates = fetch_candidates(
        db_path=db_path,
        min_confidence=args.min_confidence,
        limit=args.limit,
    )

    filtered = [c for c in candidates if c.normalized_key not in exclusions]
    payload_rows = [c.to_import_row(batch_id=batch_id) for c in filtered]

    payload = {
        "generated_at": datetime.now().isoformat(),
        "batch_id": batch_id,
        "db_path": str(db_path),
        "min_confidence": args.min_confidence,
        "excluded_terms": sorted(exclusions),
        "subscriptions": payload_rows,
    }

    with output_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)

    print(f"batch_id={batch_id}")
    print(f"db_path={db_path}")
    print(f"min_confidence={args.min_confidence}")
    print(f"candidates_before_exclusions={len(candidates)}")
    print(f"candidates_after_exclusions={len(filtered)}")
    print(f"output={output_path}")
    if filtered:
        print("top_services=" + ", ".join(c.service_name for c in filtered[:10]))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
