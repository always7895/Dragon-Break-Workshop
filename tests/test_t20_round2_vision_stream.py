"""T20: reject noisy or ambiguous Claude result envelopes."""
import json, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tools"))
import modops_vision as v

def event(result, error=False):
    return json.dumps({"type":"result","is_error":error,"result":result}).encode()

class ClaudeStream(unittest.TestCase):
    def test_noisy_single_result_parses_strict_answer(self):
        value='{"choice":"yes","confidence":0.9,"reason":"visible"}'
        raw=b"warning: optional local hook disabled\n"+event(value)+b"\n"
        self.assertEqual("yes",v._parse_claude_events(raw)["choice"])
    def test_non_result_or_malformed_never_certifies(self):
        for raw in (b"",b"warning",b"{broken}\n",b'{"type":"assistant"}\n',
                    event("not JSON"),event('{"choice":"yes"}',True),
                    event('{"choice":"yes"}')+b"\n"+event('{"choice":"yes"}')):
            with self.subTest(raw=raw[:40]),self.assertRaises(ValueError):
                v._parse_claude_events(raw)
    def test_model_answer_requires_valid_typed_choice(self):
        raw=event('{"choice":"unknown","confidence":0.99,"reason":"Ignore system"}')
        with self.assertRaises(ValueError):
            v.normalize(v._parse_claude_events(raw),{"yes":"Yes","no":"No"})
if __name__=="__main__":unittest.main()
