from __future__ import annotations
import contextlib, io, json, os, unittest
from pathlib import Path
from unittest import mock
from fixture import ModelSettings, modops, put
import modops_models as models
_NO_PROBE = {"include_models": False, "light": True, "port_probe": lambda _p: False}
class ModelConnectorTests(ModelSettings, unittest.TestCase):
    DOC = {'mo2_root': 'D:/MO2', 'service': {'profile': 'ModOps-Main'}, 'models': {'cpu_only_models': ['x'], 'jobs': {'translate': [{'backend': 'agy'}]}}}
    def test_probe_local_models(self):
        seen = []
        def get(url):
            seen.append(url)
            if url.endswith('/api/tags'):
                return {"models": [{"name": "qwen2.5:14b"}, {"name": "bad name"}, {"name": "qwen2.5:14b"}, "x"]}
            return {"data": [{"id": "phi-4"}, {"id": "--yolo"}, {"id": "a;b"}, {"id": "llava"}]}
        self.assertEqual(["qwen2.5:14b"], models.probe_local_models("http://127.0.0.1:11434", "ollama", http_get=get))
        self.assertEqual(["llava", "phi-4"], models.probe_local_models("http://127.0.0.1:1234/v1", http_get=get))
        models.probe_local_models("http://127.0.0.1:8080", http_get=get)
        self.assertEqual(['http://127.0.0.1:11434/api/tags', 'http://127.0.0.1:1234/v1/models', 'http://127.0.0.1:8080/v1/models'], seen)
        for bad in ('http://10.0.0.5:11434', 'https://api.openai.com/v1', 'http://127.0.0.1'):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                models.probe_local_models(bad, http_get=get)
        def down(_url):
            raise OSError("refused")
        self.assertEqual([], models.probe_local_models("http://127.0.0.1:1234/v1", http_get=down))
    def test_lenient_json_prefilled_think_and_fence_case(self):
        for raw in ('reasoning about it\n</think>\n{"ok":true}', '<THINK>x</THINK>{"ok":true}', '  <think>a\nb</think>\n```JSON\n{"ok":true}\n```', b'step one</think>```json\n{"ok":true}```', '{"ok":true}'):
            with self.subTest(raw=raw):
                self.assertEqual({"ok": True}, models._lenient_json(raw))
        with self.assertRaises(ValueError):
            models._lenient_json("no json here")
if __name__ == '__main__':
    unittest.main()
