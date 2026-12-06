"""Regression tests: Gemini thought_signature preservation across the
agentic tool-calling cycle.

Gemini 3+ rejects follow-up requests when functionCall parts are resent
without their original thought_signature. These tests verify the signature
survives: response part -> ToolCallSpec -> JSON transcript dict ->
rebuilt Content/Part for the next request.

Run from backend/:  .venv/Scripts/python -m unittest tests.test_gemini_signature -v
"""

import base64
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.providers.base import ToolCallSpec, call_spec_to_dict
from app.providers.gemini_provider import _native_contents, _spec_from_part

SIG = b"\x00\x01\x02thought-signature-bytes\xff"
SIG_B64 = base64.b64encode(SIG).decode("ascii")


def fake_part(*, name="calculator", args=None, sig=SIG, text=None, call_id=None):
    fc = SimpleNamespace(id=call_id, name=name, args=args or {})
    return SimpleNamespace(function_call=fc, thought_signature=sig, text=text)


class TestSignatureExtraction(unittest.TestCase):
    def test_spec_from_part_preserves_signature(self):
        spec = _spec_from_part(fake_part(name="calculator", args={"expression": "2+2"}), 0)
        self.assertIsNotNone(spec)
        self.assertEqual(spec.name, "calculator")
        self.assertEqual(spec.arguments, {"expression": "2+2"})
        self.assertEqual(spec.thought_signature, SIG)

    def test_spec_from_part_without_signature(self):
        spec = _spec_from_part(fake_part(sig=None), 0)
        self.assertIsNone(spec.thought_signature)

    def test_spec_from_part_ignores_text_parts(self):
        self.assertIsNone(_spec_from_part(SimpleNamespace(function_call=None, text="hi", thought_signature=None), 0))


class TestTranscriptRoundTrip(unittest.TestCase):
    def test_signature_survives_json_serialization(self):
        spec = ToolCallSpec(
            id="c1", name="calculator", arguments={"expression": "1+1"}, thought_signature=SIG
        )
        d = call_spec_to_dict(spec)
        # simulate DB JSON round-trip
        d2 = json.loads(json.dumps(d))
        self.assertEqual(d2["thought_signature"], SIG_B64)

    def test_native_contents_restores_signature_on_part(self):
        transcript = [
            {"type": "msg", "role": "system", "content": "sys"},
            {"type": "msg", "role": "user", "content": "what is 2+2?"},
            {
                "type": "tool_calls",
                "text": None,
                "calls": [
                    {
                        "id": "c1",
                        "name": "calculator",
                        "arguments": {"expression": "2+2"},
                        "thought_signature": SIG_B64,
                    }
                ],
            },
            {
                "type": "tool_result",
                "call_id": "c1",
                "name": "calculator",
                "ok": True,
                "result": {"value": 4},
            },
            {"type": "msg", "role": "user", "content": "thanks"},
        ]
        system, contents = _native_contents(transcript)
        self.assertEqual(system, "sys")

        # find the model content carrying the function_call part
        model_contents = [c for c in contents if c.role == "model"]
        self.assertTrue(model_contents)
        fc_parts = [
            p for c in model_contents for p in c.parts if getattr(p, "function_call", None)
        ]
        self.assertEqual(len(fc_parts), 1)
        part = fc_parts[0]
        self.assertEqual(part.function_call.name, "calculator")
        self.assertEqual(part.function_call.args, {"expression": "2+2"})
        self.assertEqual(part.thought_signature, SIG)  # exact bytes restored

    def test_parallel_calls_keep_order_and_signatures(self):
        calls = [
            {"id": f"c{i}", "name": f"tool{i}", "arguments": {}, "thought_signature": base64.b64encode(f"sig{i}".encode()).decode()}
            for i in range(3)
        ]
        transcript = [
            {"type": "msg", "role": "user", "content": "go"},
            {"type": "tool_calls", "text": None, "calls": calls},
        ]
        _, contents = _native_contents(transcript)
        model = [c for c in contents if c.role == "model"][0]
        fc_parts = [p for p in model.parts if getattr(p, "function_call", None)]
        self.assertEqual([p.function_call.name for p in fc_parts], ["tool0", "tool1", "tool2"])
        self.assertEqual(
            [p.thought_signature for p in fc_parts],
            [b"sig0", b"sig1", b"sig2"],
        )

    def test_missing_signature_key_is_tolerated(self):
        transcript = [
            {"type": "msg", "role": "user", "content": "go"},
            {"type": "tool_calls", "text": None,
             "calls": [{"id": "c1", "name": "calculator", "arguments": {}}]},
        ]
        _, contents = _native_contents(transcript)
        part = [p for c in contents for p in c.parts if getattr(p, "function_call", None)][0]
        self.assertIsNone(part.thought_signature)


if __name__ == "__main__":
    unittest.main()
