import importlib.util
import json
import os
import threading
import time
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("bridge", Path(__file__).parents[1] / "system/bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)

class TestBridge(unittest.TestCase):
    def test_cpu(self):
        self.assertEqual(bridge.cpu_percent((10, 8), (20, 13)), 50)
        self.assertIsNone(bridge.cpu_percent((10, 8), (10, 8)))

    def test_api(self):
        with patch.dict(os.environ, {"FUTUREHOME_SYSTEM_TOKEN": "x"*64}):
            with bridge.CACHE_LOCK:
                bridge.CACHE.update({"cpu_usage": 23, "_monotonic":time.monotonic()})
            server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = "http://127.0.0.1:" + str(server.server_port)
            auth = {"Authorization":"Bearer "+"x"*64}
            try:
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(url + "/status")
                self.assertEqual(ctx.exception.code, 401)
                with urllib.request.urlopen(urllib.request.Request(url + "/status", headers=auth)) as r:
                    self.assertEqual(json.load(r), {"cpu_usage": 23})
                with patch.object(bridge, "command") as mocked:
                    for route, headers in [("/action/reboot",{}),("/action/anything",auth)]:
                        with self.assertRaises(urllib.error.HTTPError):
                            urllib.request.urlopen(urllib.request.Request(url+route, headers=headers, method="POST"))
                    mocked.assert_not_called()
                    mocked.return_value.returncode = 0
                    with urllib.request.urlopen(urllib.request.Request(url+"/action/backup",headers=auth,method="POST")) as r:
                        self.assertEqual(r.status, 202)
                    self.assertEqual(mocked.call_args.args[-1], "backup")
            finally:
                server.shutdown()
                server.server_close()

if __name__ == "__main__":
    unittest.main()
