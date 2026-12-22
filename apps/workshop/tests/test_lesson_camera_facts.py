"""RFC-0049 (the camera-image lesson): the OAK-D Lite's, the D435f's and the iPhone's pages carry the facts the lesson needs, each with the maker's quote, its source and
the place in the document, and nothing Apple does not say."""
import json
import unittest
from pathlib import Path

from outpost_workshop import sensorpage as sp

REPO = Path(__file__).resolve().parents[3]
SENSORS = REPO / "sensors"
OAK_PAGE = "https://docs.luxonis.com/hardware/products/OAK-D%20Lite"
OAK_DS = "https://github.com/luxonis/oak-hardware/blob/master/DM9095_OAK-D-LITE_DepthAI_USB3C/Datasheet/OAK-D-Lite_Datasheet.pdf"
D400 = "https://www.realsenseai.com/wp-content/uploads/2026/03/RealSense-D400-Series-Datasheet-Mar-2026.pdf"
APPLE = "https://support.apple.com/en-us/111829"
APPLE_MAIN = ("48MP Main: 24 mm, ƒ/1.78 aperture, second‑generation sensor‑shift optical image stabilization, 100% Focus Pixels, "
              "support for super‑high‑resolution photos (24MP and 48MP)")

# key -> (value, unit, source, the quote, a string the locator must hold)
OAK = {
    "colour_width_px": (4208, "px", OAK_DS, "Active pixels 4208x3120 @60fps", "5.1 Center Color Camera"),
    "colour_height_px": (3120, "px", OAK_DS, "Active pixels 4208x3120 @60fps", "5.1 Center Color Camera"),
    "colour_fps_at_max_res": (60, "Hz", OAK_DS, "Active pixels 4208x3120 @60fps", "5.1 Center Color Camera"),
    "colour_vfov_deg": (54, "deg", OAK_PAGE, "IMX214 Type Color DFOV / HFOV / VFOV 81° / 69° / 54°", "Sensor 2"),
    "colour_shutter": ("rolling", None, OAK_DS, "1x center 4-lane MIPI connects IMX214 13.1 MP color rolling shutter camera", "1 Features"),
    "mono_shutter": ("global", None, OAK_DS, "2x 1-lane MIPI connects OV7251 0.31MP global shutter cameras with no IR filter", "1 Features"),
}
D435 = {
    "colour_hfov_deg": (69, "deg", D400, "Color Camera FOV H:69 /V:42 /D:77", "Table 3-49"),
    "colour_vfov_deg": (42, "deg", D400, "Color Camera FOV H:69 /V:42 /D:77", "Table 3-49"),
    "colour_sensor": ("OV2740", None, D400, "Color Sensor OV2740", "Table 3-49"),
    "colour_width_px": (1920, "px", D400, "1920 x 1080 6, 15, 30", "Table 4-2"),
    "colour_height_px": (1080, "px", D400, "1920 x 1080 6, 15, 30", "Table 4-2"),
    "colour_fps_at_max_res": (30, "Hz", D400, "1920 x 1080 6, 15, 30", "Table 4-2"),
}
IPHONE = {
    "main_camera_focal_length_mm": (24, "mm", APPLE, APPLE_MAIN, "Camera"),
    "main_camera_pixels": (48000000, "1", APPLE, APPLE_MAIN, "Camera"),
}


def page(sid):
    return json.loads((SENSORS / sid / "sensor.json").read_text())


class NewFacts(unittest.TestCase):
    def test_each_new_fact_has_its_value_source_quote_and_place_and_is_official(self):
        for sid, table in (("oak", OAK), ("d435", D435), ("iphone15pro", IPHONE)):
            facts = page(sid)["facts"]
            for key, (value, unit, source, quote, place) in table.items():
                with self.subTest(f"{sid}.{key}"):
                    f = facts[key]
                    self.assertEqual((f["value"], f["unit"], f["source"], f["official"], f["read_at"]), (value, unit, source, True, "2026-12-22"))
                    self.assertIn(quote, f["quote"])
                    self.assertIn(place, f["locator"])

    def test_the_pages_still_validate_and_name_the_document_each_new_fact_comes_from(self):
        for sid, table in (("oak", OAK), ("d435", D435), ("iphone15pro", IPHONE)):
            raw = page(sid)
            sp.validate_sensor(raw)
            urls = {d["url"] for d in raw["documents"]}
            for key, row in table.items():
                self.assertIn(row[2], urls, f"{sid}.{key}")

    def test_the_oaks_datasheet_is_a_document_after_the_product_page_which_is_listed_once(self):
        docs = page("oak")["documents"]
        urls = [d["url"] for d in docs]
        self.assertEqual(urls[0], OAK_PAGE)
        self.assertEqual(urls.count(OAK_PAGE), 1)
        (ds,) = [d for d in docs if d["url"] == OAK_DS]
        self.assertEqual((ds["kind"], ds["read_at"], ds["archive"]), ("datasheet", "2026-12-22", False))
        self.assertIn("OAK-D Lite", ds["title"])

    def test_the_oaks_vertical_field_of_view_is_one_fact_with_a_locator_naming_the_sensor_block(self):
        self.assertEqual(sum(1 for k in page("oak")["facts"] if k == "colour_vfov_deg"), 1)

    def test_the_new_facts_name_no_vocabulary_term_so_promote_cannot_call_them_unreported(self):
        for sid, table in (("oak", OAK), ("d435", D435), ("iphone15pro", IPHONE)):
            for key in table:
                self.assertNotIn("term", page(sid)["facts"][key], f"{sid}.{key}")

    def test_the_facts_the_pages_already_had_are_unchanged(self):
        oak, d435 = page("oak")["facts"], page("d435")["facts"]
        self.assertEqual((oak["colour_hfov_deg"]["value"], oak["colour_hfov_deg"]["read_at"]), (69, "2026-12-16"))
        self.assertEqual((d435["stereo_baseline_m"]["value"], d435["depth_hfov_vga_deg"]["value"]), (0.05, 75))

    def test_apple_publishes_no_field_of_view_shutter_or_sensor_size_for_the_main_camera_so_the_page_has_none(self):
        facts = page("iphone15pro")["facts"]
        for key, f in facts.items():
            self.assertEqual((f["source"], f["official"]), (APPLE, True), key)
        main = sorted(k for k in facts if k.startswith("main_camera"))
        self.assertEqual(main, ["main_camera_focal_length_mm", "main_camera_mp", "main_camera_pixels"])


if __name__ == "__main__":
    unittest.main()
