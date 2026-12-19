import json
import tempfile
import unittest
from pathlib import Path
from aishift.desktop_host import service_port

class IsolationTest(unittest.TestCase):
    def test_never_use_default_managed_port(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"service.json"
            self.assertIsNone(service_port(p))
            for bad in [28894,80,65536,True,None]:
                p.write_text(json.dumps({"port":bad}),encoding="utf-8")
                with self.assertRaises(ValueError):
                    service_port(p)
            p.write_text('{"port":49388}',encoding="utf-8")
            self.assertEqual(service_port(p),49388)
