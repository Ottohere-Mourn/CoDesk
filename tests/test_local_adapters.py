"""Fast local deterministic unit tests for ODP layout preflight, Scribus CMYK TAC, and Tiled BFS."""

from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

SRC_ROOT = Path(__file__).resolve().parents[1] / "src"
if str(SRC_ROOT) not in sys.path:
    sys.path.insert(0, str(SRC_ROOT))

from open_app_interfaces.adapters.gamedev_engine import GameDevAdapter
from open_app_interfaces.adapters.libreoffice import _inspect_and_preflight_odp_stdlib, _write_odp_stdlib
from open_app_interfaces.adapters.vector_prepress import VectorPrepressAdapter


class TestLocalAdapterAlgorithms(unittest.TestCase):
    def test_odp_slide_collision_and_overflow_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.odp"
            clean = Path(td) / "clean.odp"
            _write_odp_stdlib(
                bad,
                [{
                    "width_mm": 280.0,
                    "height_mm": 157.5,
                    "text_boxes": [
                        {"x_mm": 20, "y_mm": 20, "w_mm": 120, "h_mm": 40, "text": "Title"},
                        {"x_mm": 60, "y_mm": 35, "w_mm": 120, "h_mm": 40, "text": "Colliding Box"},
                        {"x_mm": 240, "y_mm": 80, "w_mm": 80, "h_mm": 30, "text": "Overflow Box"},
                    ],
                }],
            )
            _write_odp_stdlib(
                clean,
                [{
                    "width_mm": 280.0,
                    "height_mm": 157.5,
                    "text_boxes": [
                        {"x_mm": 20, "y_mm": 15, "w_mm": 240, "h_mm": 25, "text": "Clean Header"},
                        {"x_mm": 20, "y_mm": 55, "w_mm": 110, "h_mm": 70, "text": "Left Column"},
                        {"x_mm": 150, "y_mm": 55, "w_mm": 110, "h_mm": 70, "text": "Right Column"},
                    ],
                }],
            )
            pf_bad = _inspect_and_preflight_odp_stdlib(bad)
            pf_clean = _inspect_and_preflight_odp_stdlib(clean)
            self.assertFalse(pf_bad["layout_clean"])
            self.assertEqual(pf_bad["total_overlapping_block_pairs"], 1)
            self.assertEqual(pf_bad["total_out_of_bounds_blocks"], 1)
            self.assertTrue(pf_clean["layout_clean"])

    def test_scribus_cmyk_tac_and_bleed_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            sla = Path(td) / "book.sla"
            sla.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<SCRIBUSUTF8NEW Version="1.5.8">'
                '<DOCUMENT PAGEWIDTH="595.28" PAGEHEIGHT="841.89" BleedTop="0" BleedBottom="0" BleedLeft="0" BleedRight="0">'
                '<COLOR NAME="TooHeavy" SPACE="CMYK" C="90" M="85" Y="80" K="90"/>'
                '<PAGE NUM="0" PAGEWIDTH="595.28" PAGEHEIGHT="841.89"/>'
                '</DOCUMENT></SCRIBUSUTF8NEW>',
                encoding="utf-8",
            )
            ad = VectorPrepressAdapter()
            r1 = ad.execute("scribus_preflight_sla", {"path": str(sla), "max_tac_pct": 300.0})
            self.assertTrue(r1.ok)
            self.assertFalse(r1.data["preflight_clean"])
            r2 = ad.execute(
                "scribus_update_sla",
                {"path": str(sla), "bleed_mm": 3.0, "cmyk_swatches": {"TooHeavy": [60, 40, 40, 95]}},
            )
            self.assertTrue(r2.ok)
            r3 = ad.execute("scribus_preflight_sla", {"path": str(sla), "max_tac_pct": 300.0})
            self.assertTrue(r3.data["preflight_clean"])
            self.assertAlmostEqual(r3.data["bleeds_mm"]["BleedTop"], 3.0, places=2)

    def test_tiled_bfs_reachability(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmx = Path(td) / "map.tmx"
            tmx.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<map version="1.8" width="4" height="2" tilewidth="16" tileheight="16">'
                '<layer id="1" name="Ground" width="4" height="2">'
                '<data encoding="csv">1,0,0,1,\n0,0,0,0</data></layer></map>',
                encoding="utf-8",
            )
            gd = GameDevAdapter()
            r1 = gd.execute(
                "tiled_inspect_and_reachability",
                {"path": str(tmx), "layer_name": "Ground", "passable_gids": [1], "start_rc": [0, 0], "goal_rc": [0, 3]},
            )
            self.assertFalse(r1.data["reachability"]["reachable"])
            gd.execute(
                "tiled_paint_tiles",
                {"path": str(tmx), "layer_name": "Ground", "edits": [{"row": 0, "col": 1, "gid": 1}, {"row": 0, "col": 2, "gid": 1}]},
            )
            r2 = gd.execute(
                "tiled_inspect_and_reachability",
                {"path": str(tmx), "layer_name": "Ground", "passable_gids": [1], "start_rc": [0, 0], "goal_rc": [0, 3]},
            )
            self.assertTrue(r2.data["reachability"]["reachable"])
            self.assertEqual(r2.data["reachability"]["shortest_steps"], 3)


if __name__ == "__main__":
    unittest.main()
