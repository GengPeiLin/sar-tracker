"""Runs the whole update against fake providers, with no network.

Covers what must happen when a provider misbehaves: the run fails, the
published files stay as they were, and the next run fetches the same window
again. Run with:  python -m unittest discover -s tests
"""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
import urllib.parse
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import data_checks  # noqa: E402
import fetch_sar_data as fetch  # noqa: E402

NOW = datetime.now(timezone.utc).replace(microsecond=0)
WATERMARK = NOW - timedelta(days=5)
ASF_HOST = "api.daac.asf.alaska.edu"


def iso(value: datetime) -> str:
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def square(lat: float, lon: float) -> dict:
    ring = [[lon - 1, lat - 1], [lon + 1, lat - 1], [lon + 1, lat + 1], [lon - 1, lat + 1]]
    return {"type": "Polygon", "coordinates": [[*ring, ring[0]]]}


def asf_scene(name: str, date: datetime, lat: float = 23.5) -> dict:
    return {
        "geometry": square(lat, 121.0),
        "properties": {
            "platform": "Sentinel-1A", "sceneName": name, "fileID": f"{name}-SLC",
            "startTime": iso(date), "processingLevel": "SLC", "pathNumber": 69,
            "frameNumber": 75, "flightDirection": "ASCENDING", "beamModeType": "IW",
            "url": f"https://example.test/{name}.zip",
        },
    }


class Providers:
    """Stands in for urlopen. `asf` / `copernicus` are the reply bodies."""

    def __init__(self):
        self.asf = {"features": []}
        self.copernicus = {"value": []}
        self.starts: list[str] = []

    def __call__(self, request, timeout=None):
        url = urllib.parse.urlsplit(request.full_url)
        query = urllib.parse.parse_qs(url.query)
        if url.hostname != ASF_HOST:
            body = self.copernicus
        elif query["dataset"] == ["NISAR"]:
            body = {"features": []}
        else:
            self.starts.append(query["start"][0])
            body = self.asf if query["relativeOrbit"] == ["69"] else {"features": []}
        return io.BytesIO(json.dumps(body).encode())


class UpdateRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.providers = Providers()
        catalogs = {
            name: {**config, "catalog": root / "catalog" / f"{name}.json"}
            for name, config in fetch.MISSIONS.items()
        }
        for patch in (
            mock.patch.multiple(
                fetch, OUTPUT_DIR=root, CATALOG_DIR=root / "catalog",
                LEGACY_CATALOG_FILE=root / "catalog_db.json",
                RECENT_FILE=root / "sar_recent.json", JS_FILE=root / "sar_status.js",
                META4_DIR=root / "meta4", ASF_META4=root / "asf.meta4",
                COP_META4=root / "cop.meta4", MISSIONS=catalogs, REBUILD_SCOPE="all",
                FORCE_FULL_REBUILD=False, BACKFILL_FROM="", INCREMENTAL_OVERLAP_DAYS=2,
                log=lambda message: None),
            mock.patch("urllib.request.urlopen", self.providers),
            mock.patch("time.sleep"),
            mock.patch.dict("os.environ", {"ALLOW_FRAME_DROP": ""}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        stored = fetch.process_asf_feature(asf_scene("STORED", WATERMARK - timedelta(days=1)))
        for mission, frames in (("sentinel1", [stored]), ("nisar", [])):
            fetch.save_mission_catalog(mission, {
                "bootstrap_completed": True,
                "last_successful_fetch": WATERMARK.isoformat(),
                "frames": frames,
            })

    def watermark(self) -> datetime:
        catalog = fetch.load_mission_catalog("sentinel1")
        return datetime.fromisoformat(catalog["last_successful_fetch"])

    def published(self) -> set[str]:
        frames = data_checks.read_status_file(fetch.JS_FILE)["taiwan_frames"]
        return {frame["granule"] for frame in frames}

    def stored(self) -> set[str]:
        return {f["granule"] for f in fetch.load_mission_catalog("sentinel1")["frames"]}

    def test_good_run_publishes_and_advances(self):
        self.providers.asf = {"features": [asf_scene("FRESH", NOW - timedelta(days=1))]}
        self.assertEqual(fetch.main(), 0)
        self.assertEqual(len(self.published()), 2)
        self.assertEqual(self.stored(), self.published())
        self.assertGreater(self.watermark(), WATERMARK)

    def test_empty_search_is_not_a_failure(self):
        self.assertEqual(fetch.main(), 0)
        self.assertGreater(self.watermark(), WATERMARK)

    def test_search_overlaps_the_last_fetch(self):
        fetch.main()
        expected = fetch.fmt_asf(WATERMARK - timedelta(days=2))
        self.assertTrue(self.providers.starts)
        self.assertEqual(min(self.providers.starts), expected)

    def test_error_page_with_status_200_fails_the_run(self):
        replies = {"asf": {"error": "maintenance"}, "copernicus": {"detail": "try later"}}
        for provider, reply in replies.items():
            for body in (reply, [], None):
                with self.subTest(provider=provider, body=body):
                    self.providers.asf = {"features": []}
                    self.providers.copernicus = {"value": []}
                    setattr(self.providers, provider, body)
                    with self.assertRaises(ValueError):
                        fetch.main()
                    self.assertEqual(self.watermark(), WATERMARK)
                    self.assertFalse(fetch.JS_FILE.exists())

    def test_error_page_on_a_later_copernicus_page_fails_the_run(self):
        def pages(request, timeout=None):
            if urllib.parse.urlsplit(request.full_url).hostname == "next.test":
                return io.BytesIO(b'{"detail": "try later"}')
            return self.providers(request, timeout)

        self.providers.copernicus = {"value": [], "@odata.nextLink": "https://next.test/2"}
        with mock.patch("urllib.request.urlopen", pages), self.assertRaises(ValueError):
            fetch.main()
        self.assertEqual(self.watermark(), WATERMARK)

    def test_rejected_scene_does_not_block_the_next_run(self):
        self.assertEqual(fetch.main(), 0)
        before = fetch.JS_FILE.read_bytes()
        reached = self.watermark()

        self.providers.asf = {"features": [asf_scene("BAD", NOW + timedelta(days=90))]}
        self.assertEqual(fetch.main(), 1)
        self.assertEqual(fetch.JS_FILE.read_bytes(), before)
        self.assertEqual(self.watermark(), reached)

        self.providers.asf = {"features": [asf_scene("FRESH", NOW - timedelta(days=1))]}
        self.assertEqual(fetch.main(), 0)
        self.assertEqual(len(self.published()), 2)
        self.assertFalse(any("BAD" in name for name in self.stored()))

    def test_scene_outside_taiwan_is_not_stored(self):
        self.providers.asf = {"features": [asf_scene("FAR", NOW - timedelta(days=1), lat=5.0)]}
        self.assertEqual(fetch.main(), 0)
        self.assertEqual(len(self.stored()), 1)


class MergeTests(unittest.TestCase):
    def test_copernicus_fills_what_asf_lacks(self):
        name = "S1A_IW_SLC__1SDV_20260101T100000_20260101T100027_000001_000001_0001"
        common = {"granule": name, "date": "2026-01-01T10:00:00Z", "satellite_id": "S1A",
                  "product_type": "SLC", "direction": "ASCENDING", "mode": "IW"}
        asf = {**common, "source": "ASF", "platform": "Sentinel-1A", "asf_url": "a",
               "path_number": None, "frame_number": 75}
        cop = {**common, "source": "Copernicus", "platform": "S1A", "download_url": "c",
               "path_number": 69, "frame_number": ""}
        for order in ([asf, cop], [cop, asf]):
            merged = fetch.merge_frames(order)
            self.assertEqual(len(merged), 1)
            self.assertEqual(merged[0]["source"], "ASF")
            self.assertEqual(merged[0]["path_number"], 69)
            self.assertEqual(merged[0]["frame_number"], 75)
            self.assertEqual(merged[0]["download_url"], "c")


if __name__ == "__main__":
    unittest.main()
