import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import importlib.util
import threading
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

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

    def test_unknown_profile_refused_without_creating_directory(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "unexpected"
            with self.assertRaises(SystemExit):
                portable.fetch_models(path, "typo")
            self.assertFalse(path.exists())
            with self.assertRaises(SystemExit):
                portable.verify_models(path, "typo")

    def test_profile_selection_is_shared(self):
        self.assertEqual(portable.model_items("basic"), portable.PACK["basic"])
        self.assertEqual(portable.model_items("mac-calculator"),
                         portable.PACK["basic"] + portable.PACK["mac-calculator"])

    def test_calculator_requires_apple_silicon(self):
        with patch.object(portable.platform, "system", return_value="Darwin"), \
             patch.object(portable.platform, "machine", return_value="x86_64"):
            with self.assertRaises(SystemExit):
                portable.require_profile_platform("mac-calculator")
            portable.require_profile_platform("basic")

    def test_malformed_local_setup_fails_closed(self):
        with tempfile.TemporaryDirectory() as d, patch.object(portable, "RUNTIME", Path(d)):
            for content in ("[]", "{}", "{bad", '{"profile":"typo"}'):
                (Path(d) / "setup.json").write_text(content)
                with self.assertRaises(SystemExit):
                    portable.load_setup()

    def test_service_exit_detected_and_owned_children_stopped(self):
        with tempfile.TemporaryDirectory() as d:
            session = Path(d)
            a = Mock(); a.poll.return_value = None
            b = Mock(); b.poll.return_value = 7
            services = portable.LocalServices(session, [], {"HOME": str(session)})
            services.children = [("first", a), ("failed", b)]
            with self.assertRaisesRegex(RuntimeError, "failed exited"):
                services.ensure_alive()
            services.stop()
            a.terminate.assert_called_once()
            b.terminate.assert_not_called()
            a.wait.assert_called_once_with(timeout=10)
            b.wait.assert_called_once_with(timeout=10)

    def test_redirect_refused_for_local_service(self):
        handler = portable.NoRedirect()
        self.assertIsNone(handler.redirect_request(None, None, 302, "", {}, "https://example.invalid"))

    def test_engine_bounded_requests_and_calculator(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {"GENTS_RUNTIME": d, "GENTS_PORTABLE": "1", "GENTS_ENABLE_CALCULATOR": "0", "GENTS_PORTABLE_VISION": "0"}):
            path = portable.ROOT / "offline-desktop/engine.py"
            spec = importlib.util.spec_from_file_location("portable_engine_test", path)
            engine = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(engine)
            self.assertEqual(engine.arithmetic("calculate 7 times 8"), ("7*8", "56"))
            self.assertIsNone(engine.arithmetic("1" * 5000 + "+1"))
            server = ThreadingHTTPServer(("127.0.0.1", 0), engine.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            conn = HTTPConnection("127.0.0.1", server.server_address[1], timeout=5)
            try:
                conn.request("POST", "/v1/chat/completions", "[]",
                             {"Host": "127.0.0.1:18790", "Content-Type": "application/json"})
                response = conn.getresponse()
                self.assertEqual(response.status, 400)
                self.assertEqual(json.loads(response.read())["error"], "invalid JSON")
                conn.request("POST", "/api/arm", "{}",
                             {"Host": "127.0.0.1:18790", "Content-Type": "application/json",
                              "Origin": "http://127.0.0.1:18790"})
                response = conn.getresponse()
                self.assertEqual(response.status, 403)
                self.assertEqual(json.loads(response.read())["error"], "native control disabled")
            finally:
                conn.close()
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_packages_include_only_allowlisted_model_metadata(self):
        model = json.loads(Path("model-pack.json").read_text())
        for items in model.values():
            for item in items:
                self.assertRegex(item["sha256"], r"^[a-f0-9]{64}$")
                self.assertRegex(item["revision"], r"^[a-f0-9]{40}$")

if __name__ == "__main__":
    unittest.main()
