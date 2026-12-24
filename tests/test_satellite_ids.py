"""Tests that every spacecraft has one satellite_id, whichever provider sent it.

Run with:  python -m unittest discover -s tests
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_sar_data as fetch  # noqa: E402


class SatelliteIdTests(unittest.TestCase):
    def test_spellings(self):
        for letter in "ABCD":
            for name in (f"Sentinel-1{letter}", f"SENTINEL-1{letter}", f"S1{letter}"):
                self.assertEqual(fetch.canonical_satellite_id(name), f"S1{letter}")
        self.assertEqual(fetch.canonical_satellite_id("NISAR"), "NISAR")
        self.assertEqual(fetch.canonical_satellite_id(None), "")
        self.assertEqual(fetch.canonical_satellite_id("ALOS-2"), "ALOS-2")

    def test_both_providers_agree_at_ingest(self):
        asf = fetch.process_asf_feature({"properties": {"platform": "Sentinel-1A"}})
        cop = fetch._process_copernicus_item({"Name": "S1A_IW_SLC__1SDV_X.SAFE"})
        self.assertEqual(asf["satellite_id"], "S1A")
        self.assertEqual(cop["satellite_id"], "S1A")
        self.assertEqual(asf["platform"], "Sentinel-1A")

    def test_stored_records_are_migrated(self):
        frame = {"satellite_id": "Sentinel-1C", "platform": "Sentinel-1C"}
        fetch.refresh_derived_fields([frame])
        self.assertEqual(frame["satellite_id"], "S1C")

    def test_backfill_does_not_guess_across_providers(self):
        # Same pass from both providers, but Copernicus starts one scene later,
        # so its first scene is not ASF's first scene.
        common = {"satellite_id": "S1A", "direction": "ASCENDING",
                  "path_number": 69, "product_type": "SLC", "mode": "IW"}
        asf = {**common, "source": "ASF", "platform": "Sentinel-1A", "granule": "A",
               "date": "2026-01-01T10:00:00Z", "frame_number": 70}
        cop = {**common, "source": "Copernicus", "platform": "S1A", "granule": "B",
               "date": "2026-01-02T10:00:25Z", "frame_number": ""}
        fetch.backfill_from_asf_metadata([asf, cop])
        self.assertEqual(cop["frame_number"], "")


if __name__ == "__main__":
    unittest.main()
