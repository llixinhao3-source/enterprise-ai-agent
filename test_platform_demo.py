import json
import unittest
from pathlib import Path

import demo_platform


class PlatformDemo(unittest.TestCase):
    def test_named_department(self):
        path = Path(__file__).parent / "experiments/platform/results.json"
        self.assertEqual(demo_platform.run(), json.loads(path.read_text()))
