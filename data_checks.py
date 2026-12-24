#!/usr/bin/env python3
"""
Invariants every published dataset must satisfy.

fetch_sar_data.py runs validate_export() on the payload it is about to write
and refuses to write anything if it fails, so a bad fetch stops the update
job before the commit and the deploy. CI runs this file on the committed data
for the same reason.

    python data_checks.py                       # check data/ as committed
    python data_checks.py --previous OLD.js     # also check for lost frames

Pure stdlib, like the rest of the data pipeline.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fetch_sar_data as fetch

# The wrapper that lets one file serve both file:// (<script>) and the web
# (fetch + unwrap). app.js's SAR_DATA_PREFIX must match it exactly.
SAR_DATA_PREFIX = "window.__SAR_DATA="

# A routine run only adds frames. Losing more than this share of a mission's
# frames means a source or a filter broke; an intended drop (a tightened
# filter, a rebuild) is allowed explicitly with ALLOW_FRAME_DROP=1.
MAX_FRAME_DROP = 0.01

DATA_DIR = Path(__file__).parent / "data"
STATUS_FILE = DATA_DIR / "sar_status.js"
RECENT_FILE = DATA_DIR / "sar_recent.json"

SATELLITE_ID = re.compile(r"S1[A-Z]|NISAR")

# Stop listing after this many per-frame failures of one kind; the count is
# still reported.
_MAX_EXAMPLES = 5


def wrap_sar_data(payload: dict) -> str:
    compact = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return f"{SAR_DATA_PREFIX}{compact};\n"


def unwrap_sar_data(text: str) -> dict:
    body = text.strip()
    if not body.startswith(SAR_DATA_PREFIX):
        raise ValueError(f"does not start with {SAR_DATA_PREFIX!r}: {body[:40]!r}")
    body = body[len(SAR_DATA_PREFIX):]
    if body.endswith(";"):
        body = body[:-1]
    return json.loads(body)


def read_status_file(path: Path) -> dict:
    return unwrap_sar_data(path.read_text(encoding="utf-8"))


def allow_frame_drop() -> bool:
    return os.environ.get("ALLOW_FRAME_DROP", "").lower() in {"1", "true", "yes"}


def _parse_date(value) -> datetime | None:
    text = str(value or "").replace("Z", "+00:00")
    # Python 3.11's fromisoformat stops at microseconds; some providers send more.
    text = re.sub(r"(\.\d{6})\d+", r"\1", text)
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _slim_centroid(fp: list) -> tuple[float, float]:
    """(lat, lon) of a slim footprint, a flat [lon, lat, lon, lat, ...] list."""
    lons = fp[0::2]
    lats = fp[1::2]
    return sum(lats) / len(lats), sum(lons) / len(lons)


def _footprint_error(frame: dict) -> str | None:
    # A null footprint is a scene the provider sent without one: kept on
    # purpose, see is_taiwan_s1_frame.
    if frame.get("footprint") is not None:
        # _slim_frame converts every Polygon to "fp". A leftover "footprint"
        # was not a Polygon, so the map cannot draw it and the Taiwan check
        # never saw it.
        kind = (frame["footprint"] or {}).get("type") if isinstance(frame["footprint"], dict) else type(frame["footprint"]).__name__
        return f"footprint not normalised to Polygon ({kind})"
    fp = frame.get("fp")
    if fp is None:
        return None
    if (not isinstance(fp, list) or len(fp) < 6 or len(fp) % 2
            or not all(isinstance(v, (int, float)) for v in fp)):
        return "fp is not a flat [lon, lat, ...] list of at least 3 points"
    return None


def _taiwan_error(frame: dict) -> str | None:
    mission = fetch.mission_of(frame)
    if mission == "nisar":
        if not fetch.is_taiwan_nisar_frame(frame):
            return (f"NISAR {frame.get('direction')} track {frame.get('path_number')} "
                    f"frame {frame.get('frame_number')} is not in TAIWAN_NISAR_FRAME_SPECS")
        return None
    fp = frame.get("fp")
    if not isinstance(fp, list) or len(fp) < 6:
        return None   # no footprint: kept on purpose, see is_taiwan_s1_frame
    lat, lon = _slim_centroid(fp)
    if not (fetch.S1_CENTROID_LAT_MIN <= lat <= fetch.S1_CENTROID_LAT_MAX
            and fetch.S1_CENTROID_LON_MIN <= lon <= fetch.S1_CENTROID_LON_MAX):
        return f"Sentinel-1 centroid {lat:.2f}N {lon:.2f}E is outside the Taiwan bounds"
    return None


def _frame_errors(frames: list, now: datetime) -> list[str]:
    problems: dict[str, list[str]] = {}

    def add(kind: str, granule) -> None:
        problems.setdefault(kind, []).append(str(granule))

    seen: set[str] = set()
    latest_allowed = now + timedelta(days=1)
    for frame in frames:
        if not isinstance(frame, dict):
            add("frame is not an object", repr(frame)[:60])
            continue
        granule = frame.get("granule")
        if not isinstance(granule, str) or not granule:
            add("frame has no granule name", repr(frame)[:60])
            continue
        if granule in seen:
            add("duplicate granule", granule)
        seen.add(granule)
        if not frame.get("satellite_id"):
            add("frame has no satellite_id", granule)
        # Canonicalised first, so data published before ids were normalised at
        # ingest still passes; a name nobody has mapped does not.
        elif not SATELLITE_ID.fullmatch(fetch.canonical_satellite_id(frame["satellite_id"])):
            add(f"unknown satellite_id {frame['satellite_id']!r}", granule)
        date = _parse_date(frame.get("date"))
        if date is None:
            add("date missing or not ISO 8601", granule)
        elif date > latest_allowed:
            add("date is in the future", granule)
        for check in (_footprint_error, _taiwan_error):
            message = check(frame)
            if message:
                add(message, granule)

    errors = []
    for kind, granules in problems.items():
        shown = ", ".join(granules[:_MAX_EXAMPLES])
        more = f" (+{len(granules) - _MAX_EXAMPLES} more)" if len(granules) > _MAX_EXAMPLES else ""
        errors.append(f"{len(granules)} frame(s): {kind}: {shown}{more}")
    return errors


def _mission_counts(frames: list) -> dict[str, int]:
    counts: dict[str, int] = {}
    for frame in frames:
        if isinstance(frame, dict):
            mission = fetch.mission_of(frame)
            counts[mission] = counts.get(mission, 0) + 1
    return counts


def validate_export(payload: dict, recent: dict | None = None,
                    previous: dict | None = None, *, allow_drop: bool = False,
                    now: datetime | None = None) -> list[str]:
    """Every reason this dataset must not be published; empty if it may be.

    payload   the full-history object written to sar_status.js
    recent    the object written to sar_recent.json, if any
    previous  the dataset currently published, to detect lost frames
    """
    now = now or datetime.now(timezone.utc)
    errors: list[str] = []

    frames = payload.get("taiwan_frames")
    if not isinstance(frames, list) or not frames:
        return ["taiwan_frames is missing or empty"]
    if payload.get("total_frames") != len(frames):
        errors.append(f"total_frames is {payload.get('total_frames')} "
                      f"but taiwan_frames holds {len(frames)}")
    errors.extend(_frame_errors(frames, now))

    if recent is not None:
        recent_frames = recent.get("taiwan_frames")
        if not isinstance(recent_frames, list):
            errors.append("recent: taiwan_frames is missing")
        else:
            if recent.get("total_frames") != len(recent_frames):
                errors.append(f"recent: total_frames is {recent.get('total_frames')} "
                              f"but taiwan_frames holds {len(recent_frames)}")
            full = {f.get("granule") for f in frames if isinstance(f, dict)}
            missing = [f.get("granule") for f in recent_frames
                       if isinstance(f, dict) and f.get("granule") not in full]
            if missing:
                errors.append(f"recent: {len(missing)} frame(s) not in the full history: "
                              + ", ".join(map(str, missing[:_MAX_EXAMPLES])))

    if previous is not None and not allow_drop:
        before = _mission_counts(previous.get("taiwan_frames") or [])
        after = _mission_counts(frames)
        for mission, old in sorted(before.items()):
            new = after.get(mission, 0)
            if old and new < old * (1 - MAX_FRAME_DROP):
                errors.append(
                    f"{mission}: {old} -> {new} frames ({(old - new) / old:.1%} lost); "
                    f"set ALLOW_FRAME_DROP=1 if this is intended")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the published SAR dataset.")
    parser.add_argument("--status", type=Path, default=STATUS_FILE)
    parser.add_argument("--recent", type=Path, default=RECENT_FILE)
    parser.add_argument("--previous", type=Path,
                        help="an earlier sar_status.js to compare frame counts against")
    args = parser.parse_args(argv)

    try:
        payload = read_status_file(args.status)
        recent = json.loads(args.recent.read_text(encoding="utf-8"))
        previous = read_status_file(args.previous) if args.previous else None
    except (OSError, ValueError) as exc:
        print(f"FAIL: cannot read data: {exc}")
        return 1

    errors = validate_export(payload, recent, previous, allow_drop=allow_frame_drop())
    for error in errors:
        print(f"FAIL: {error}")
    if errors:
        return 1
    print(f"OK: {len(payload['taiwan_frames'])} frames, "
          f"{len(recent['taiwan_frames'])} recent, version {payload.get('version')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
