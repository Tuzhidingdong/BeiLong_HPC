#!/usr/bin/env python3
"""Conservative BSCC-A resource advice from matching successful production runs."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

SKILL_REL = Path(".agents") / "skills" / "bscc-a-hpc-workflow"


def duration_seconds(value):
    if not value:
        return None
    value = str(value).strip()
    days = 0
    if "-" in value:
        day_text, value = value.split("-", 1)
        if not day_text.isdigit():
            return None
        days = int(day_text)
    parts = value.split(":")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return None
    hours, minutes, seconds = map(int, parts)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds


def memory_gib(value):
    if not value:
        return None
    match = re.fullmatch(
        r"\s*([0-9]+(?:\.[0-9]+)?)\s*([KMGTP]?)\s*", str(value), re.I
    )
    if not match:
        return None
    unit = match.group(2).upper() or "B"
    scale = {
        "B": 1, "K": 1024, "M": 1024**2, "G": 1024**3,
        "T": 1024**4, "P": 1024**5,
    }[unit]
    return float(match.group(1)) * scale / 1024**3


def matching_records(root, software, module, workload):
    folder = root / SKILL_REL / ".hpc" / "job-records"
    matches = []
    if not folder.is_dir():
        return matches
    for path in folder.glob("*.json"):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        slurm = record.get("slurm", {})
        application = record.get("application", {})
        if record.get("schema_version") != 1 or record.get("purpose") != "production":
            continue
        if record.get("status") != "PASS" or application.get("normal_termination") is not True:
            continue
        if record.get("software", "").lower() != software.lower():
            continue
        if record.get("module", "").lower() != module.lower():
            continue
        if record.get("workload_class") != workload:
            continue
        if slurm.get("state") != "COMPLETED" or slurm.get("exit_code") not in {"0:0", "0"}:
            continue
        matches.append(record)
    return sorted(matches, key=lambda record: record.get("created_at_utc", ""))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--software", required=True)
    parser.add_argument("--module", required=True)
    parser.add_argument("--workload-class", required=True)
    parser.add_argument("--memory-margin", type=float, default=1.30)
    parser.add_argument("--time-margin", type=float, default=1.50)
    args = parser.parse_args()
    if args.memory_margin < 1 or args.time_margin < 1:
        parser.error("margins must be >= 1.0")

    root = Path(args.project_root).expanduser().resolve(strict=True)
    records = matching_records(root, args.software, args.module, args.workload_class)
    print(f"software={args.software}")
    print(f"module={args.module}")
    print(f"workload_class={args.workload_class}")
    print(f"matching_successful_production_runs={len(records)}")
    if not records:
        print("recommendation=INSUFFICIENT_EVIDENCE")
        print("No numeric resource estimate invented; smoke and benchmark runs are excluded.")
        return 0

    latest = records[-1]
    slurm = latest["slurm"]
    result = {
        "reference_job_id": latest.get("job_id"),
        "sample_count": len(records),
        "confidence": "LOW" if len(records) == 1 else "MEDIUM",
        "nodes_reference": slurm.get("nodes", 1),
        "ntasks_reference": slurm.get("ntasks", 1),
        "cpus_per_task_reference": slurm.get("cpus_per_task", 1),
        "partition_reference": slurm.get("partition"),
        "gres_reference": slurm.get("gres"),
        "memory": "NO_AUTOMATIC_ESTIMATE",
        "time_limit": "NO_AUTOMATIC_ESTIMATE",
        "note": "Advisory only; no script is modified and no job is submitted.",
    }
    elapsed = [
        duration_seconds(record.get("slurm", {}).get("elapsed"))
        for record in records
    ]
    elapsed = [value for value in elapsed if value and value > 0]
    if elapsed:
        minutes = max(1, math.ceil(max(elapsed) * args.time_margin / 60))
        result["time_limit"] = f"{minutes} minutes (maximum elapsed x {args.time_margin:g})"

    whole_job_peaks = [
        float(record["slurm"]["memory_peak_job_gib"])
        for record in records
        if record.get("slurm", {}).get("memory_peak_job_gib") is not None
        and record.get("slurm", {}).get("memory_peak_source")
        in {"sacct:TRESUsageInMax", "site-monitoring"}
    ]
    if len(whole_job_peaks) == len(records):
        peak = max(whole_job_peaks)
        result["memory"] = (
            f"{max(1, math.ceil(peak * args.memory_margin))}G "
            f"(whole-job peak {peak:.2f} GiB x {args.memory_margin:g})"
        )
    elif all(
        int(record.get("slurm", {}).get("nodes") or 1) == 1
        and int(record.get("slurm", {}).get("ntasks") or 1) == 1
        for record in records
    ):
        peaks = [
            memory_gib(record.get("slurm", {}).get("max_rss"))
            for record in records
        ]
        if len(peaks) == len(records) and all(value and value > 0 for value in peaks):
            peak = max(peaks)
            result["memory"] = (
                f"{max(1, math.ceil(peak * args.memory_margin))}G "
                f"(single-task MaxRSS {peak:.2f} GiB x {args.memory_margin:g})"
            )

    if result["memory"] == "NO_AUTOMATIC_ESTIMATE":
        result["memory_note"] = (
            "No verified whole-job memory peak. For MPI/multi-task jobs, MaxRSS is "
            "one task's peak, not total memory; do not invent an aggregate estimate."
        )
    if len(records) == 1:
        result["confidence_note"] = "One matching production run: preliminary reference only."
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
