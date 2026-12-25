import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import portable


class TestPortable(unittest.TestCase):
    def test_installers_use_versioned_dependency_manifests(self):
        self.assertEqual(portable.OPENWEBUI_REQUIREMENTS.read_text().split("open-webui==", 1)[1].strip(), portable.OPENWEBUI)
        trainer = (portable.ROOT / "dependencies/trainer/requirements.txt").read_text()
        self.assertIn("mlx-lm==", trainer)
        self.assertIn("transformers==", trainer)

    def test_basic_needs_one_weight_only(self):
        self.assertEqual(len(portable.PACK["basic"]), 1)
        self.assertEqual(len(portable.PACK["mac-calculator"]), 2)

    def test_model_missing_fails(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                portable.verify_models(Path(d), "basic")

    def test_no_cloud_credentials_in_child_env(self):
        with patch.dict(os.environ, {"OPENAI_API_KEY":"do-not-leak"}):
            self.assertNotIn("OPENAI_API_KEY", portable.clean_env(Path("/tmp/synthetic")))

    def test_unsafe_launch_refuses(self):
        result = subprocess.run([sys.executable, "portable.py", "run"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Disconnect", result.stderr)

    def test_packages_include_only_allowlisted_model_metadata(self):
        model = json.loads(Path("model-pack.json").read_text())
        for items in model.values():
            for item in items:
                self.assertRegex(item["sha256"], r"^[a-f0-9]{64}$")
                self.assertRegex(item["revision"], r"^[a-f0-9]{40}$")

if __name__ == "__main__":
    unittest.main()
