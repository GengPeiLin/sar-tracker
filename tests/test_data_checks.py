"""Tests for the publication gate in data_checks.py.

Each test breaks a copy of the committed dataset in one specific way and
checks the gate rejects it, so a gate that silently stops checking something
fails here. Run with:  python -m unittest discover -s tests
"""

from __future__ import annotations

import copy
import json
import re
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import data_checks  # noqa: E402
import fetch_sar_data as fetch  # noqa: E402


class GateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        full = data_checks.read_status_file(data_checks.STATUS_FILE)
        frames = full["taiwan_frames"]
        s1 = [f for f in frames if fetch.mission_of(f) == "sentinel1"][:200]
        nisar = [f for f in frames if fetch.mission_of(f) == "nisar"][:50]
        assert s1 and nisar, "committed data must hold both missions"
        cls.full = full
        cls.recent = json.loads(data_checks.RECENT_FILE.read_text(encoding="utf-8"))
        cls.base = {**full, "taiwan_frames": s1 + nisar, "total_frames": len(s1) + len(nisar)}

    def payload(self):
        return copy.deepcopy(self.base)

    def first(self, payload, mission):
        return next(f for f in payload["taiwan_frames"] if fetch.mission_of(f) == mission)

    def assertRejected(self, payload, fragment, **kwargs):
        errors = data_checks.validate_export(payload, **kwargs)
        self.assertTrue(any(fragment in e for e in errors),
                        f"expected an error containing {fragment!r}, got {errors}")

    # ── the real data ────────────────────────────────────────────────────
    def test_committed_data_passes(self):
        self.assertEqual(data_checks.validate_export(self.full, self.recent), [])

    def test_sample_passes(self):
        self.assertEqual(data_checks.validate_export(self.payload()), [])

    # ── file format ──────────────────────────────────────────────────────
    def test_wrap_round_trips(self):
        payload = self.payload()
        self.assertEqual(data_checks.unwrap_sar_data(data_checks.wrap_sar_data(payload)), payload)

    def test_unwrap_rejects_other_prefix(self):
        with self.assertRaises(ValueError):
            data_checks.unwrap_sar_data('window.__SAR_DATA = {"a":1};')

    def test_app_js_uses_the_same_prefix(self):
        source = (ROOT / "app.js").read_text(encoding="utf-8")
        match = re.search(r"const SAR_DATA_PREFIX = '([^']*)'", source)
        self.assertIsNotNone(match, "SAR_DATA_PREFIX not found in app.js")
        self.assertEqual(match.group(1), data_checks.SAR_DATA_PREFIX)

    # ── structure ────────────────────────────────────────────────────────
    def test_empty(self):
        payload = self.payload()
        payload["taiwan_frames"] = []
        self.assertRejected(payload, "missing or empty")

    def test_total_mismatch(self):
        payload = self.payload()
        payload["total_frames"] += 1
        self.assertRejected(payload, "total_frames")

    def test_duplicate_granule(self):
        payload = self.payload()
        payload["taiwan_frames"].append(copy.deepcopy(payload["taiwan_frames"][0]))
        payload["total_frames"] += 1
        self.assertRejected(payload, "duplicate granule")

    def test_missing_satellite(self):
        payload = self.payload()
        payload["taiwan_frames"][0]["satellite_id"] = ""
        self.assertRejected(payload, "no satellite_id")

    def test_unknown_satellite(self):
        payload = self.payload()
        payload["taiwan_frames"][0]["satellite_id"] = "Sentinel 1 A"
        self.assertRejected(payload, "unknown satellite_id")

    def test_bad_date(self):
        payload = self.payload()
        payload["taiwan_frames"][0]["date"] = "yesterday"
        self.assertRejected(payload, "not ISO 8601")

    def test_future_date(self):
        payload = self.payload()
        payload["taiwan_frames"][0]["date"] = "2999-01-01T00:00:00Z"
        self.assertRejected(payload, "in the future")

    def test_date_tolerance_is_one_day(self):
        now = datetime.now(timezone.utc)
        for hours, ok in ((23, True), (25, False)):
            payload = self.payload()
            payload["taiwan_frames"][0]["date"] = (now + timedelta(hours=hours)).isoformat()
            errors = data_checks.validate_export(payload, now=now)
            self.assertEqual(errors == [], ok, errors)

    def test_missing_granule(self):
        for value in (None, "", 7):
            payload = self.payload()
            payload["taiwan_frames"][0]["granule"] = value
            self.assertRejected(payload, "no granule name")

    # ── footprints and geography ─────────────────────────────────────────
    def test_unnormalised_multipolygon(self):
        payload = self.payload()
        frame = payload["taiwan_frames"][0]
        frame.pop("fp", None)
        frame["footprint"] = {"type": "MultiPolygon", "coordinates": [[[[121, 23], [122, 23], [122, 24]]]]}
        self.assertRejected(payload, "not normalised to Polygon")

    def test_malformed_fp(self):
        payload = self.payload()
        # An odd count, and a line of two points.
        for fp in ([121.0, 23.0, 122.0], [121.0, 23.0, 122.0, 24.0]):
            payload["taiwan_frames"][0]["fp"] = fp
            self.assertRejected(payload, "flat [lon, lat")

    def test_s1_scene_elsewhere(self):
        # The leak the longitude bound exists for: a T42 scene over Pakistan.
        payload = self.payload()
        frame = self.first(payload, "sentinel1")
        frame["fp"] = [66.0, 23.0, 68.0, 23.0, 68.0, 24.5, 66.0, 24.5]
        self.assertRejected(payload, "outside the Taiwan bounds")

    def test_s1_scene_at_the_wrong_latitude(self):
        payload = self.payload()
        frame = self.first(payload, "sentinel1")
        for south in (10.0, 35.0):
            frame["fp"] = [120.0, south, 122.0, south, 122.0, south + 1, 120.0, south + 1]
            self.assertRejected(payload, "outside the Taiwan bounds")

    def test_s1_without_footprint_is_kept(self):
        payload = self.payload()
        self.first(payload, "sentinel1").pop("fp", None)
        self.assertEqual(data_checks.validate_export(payload), [])

    def test_s1_with_null_footprint_is_kept(self):
        # What the export holds when a provider sends no geometry at all.
        payload = self.payload()
        frame = self.first(payload, "sentinel1")
        frame.pop("fp", None)
        frame["footprint"] = None
        self.assertEqual(data_checks.validate_export(payload), [])

    def test_nisar_off_allowlist(self):
        payload = self.payload()
        self.first(payload, "nisar")["path_number"] = 999
        self.assertRejected(payload, "TAIWAN_NISAR_FRAME_SPECS")

    # ── recent file ──────────────────────────────────────────────────────
    def test_recent_frame_not_in_full(self):
        payload = self.payload()
        stray = copy.deepcopy(payload["taiwan_frames"][0])
        stray["granule"] = "NOT_IN_FULL"
        recent = {"taiwan_frames": [stray], "total_frames": 1}
        self.assertRejected(payload, "not in the full history", recent=recent)

    def test_recent_total_mismatch(self):
        payload = self.payload()
        recent = {"taiwan_frames": payload["taiwan_frames"][:1], "total_frames": 2}
        self.assertRejected(payload, "recent: total_frames", recent=recent)

    # ── lost frames ──────────────────────────────────────────────────────
    def drop_nisar(self, keep):
        previous = self.payload()
        payload = self.payload()
        nisar = [f for f in payload["taiwan_frames"] if fetch.mission_of(f) == "nisar"]
        payload["taiwan_frames"] = [
            f for f in payload["taiwan_frames"] if fetch.mission_of(f) != "nisar"
        ] + nisar[:keep]
        payload["total_frames"] = len(payload["taiwan_frames"])
        return payload, previous

    def test_lost_mission(self):
        payload, previous = self.drop_nisar(0)
        self.assertRejected(payload, "nisar: 50 -> 0", previous=previous)

    def test_loss_limit_is_one_percent(self):
        previous = self.payload()   # 200 Sentinel-1 frames
        for lost, ok in ((2, True), (3, False)):
            payload = self.payload()
            payload["taiwan_frames"] = payload["taiwan_frames"][lost:]
            payload["total_frames"] -= lost
            errors = data_checks.validate_export(payload, previous=previous)
            self.assertEqual(errors == [], ok, errors)

    def test_lost_frames_allowed_when_intended(self):
        payload, previous = self.drop_nisar(0)
        self.assertEqual(
            data_checks.validate_export(payload, previous=previous, allow_drop=True), [])

    def test_growth_is_fine(self):
        payload, previous = self.drop_nisar(50)
        previous["taiwan_frames"] = previous["taiwan_frames"][:-10]
        self.assertEqual(data_checks.validate_export(payload, previous=previous), [])


if __name__ == "__main__":
    unittest.main()
