import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "controller", Path(__file__).parents[1] / "automation" / "controller.py"
)
ctrl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ctrl)


class ControllerTests(unittest.TestCase):
    def test_schema_strips_repo_id_and_prompt_is_isolated(self):
        root = Path(__file__).parents[1]
        charter = (root / "artist/CHARTER.md").read_text(encoding="utf-8")
        schema = (root / "artist/action.schema.json").read_text(encoding="utf-8")
        stripped = ctrl.strip_schema_identifiers(schema)
        self.assertNotIn("$id", json.loads(stripped))
        self.assertNotIn("AbstractEyes", stripped)
        self.assertNotIn("0xF1FA", stripped)

        prompt = ctrl.build_artist_prompt("green", charter, stripped, image_ref="@canvas.png")
        self.assertIn("Assigned channel: green", prompt)
        self.assertIn("Leave the next arrival something to misremember.", prompt)
        self.assertIn("@canvas.png", prompt)
        for forbidden in ("AbstractEyes", "0xF1FA", "edition-01", "slot ", "CONTROLLER", "README"):
            self.assertNotIn(forbidden, prompt)

    def test_parse_artist_json_raw_and_single_fence(self):
        raw = '{"action":"pass"}'
        self.assertEqual(ctrl.parse_artist_json(raw), {"action": "pass"})

        fenced = '```json\n{"action":"stroke","path":[[0.5,0.5]],"width_pixels":4,"target":200,"opacity":1}\n```'
        parsed = ctrl.parse_artist_json(fenced)
        self.assertEqual(parsed["action"], "stroke")

        with self.assertRaises(Exception):
            ctrl.parse_artist_json('Here is my stroke: {"action":"pass"}')

        with self.assertRaises(ValueError):
            ctrl.parse_artist_json("[1, 2, 3]")


if __name__ == "__main__":
    unittest.main()
