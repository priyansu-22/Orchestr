"""Gemini provider error-mapping tests.

Regression coverage for the bug where Google returns HTTP 400
INVALID_ARGUMENT / API_KEY_INVALID for bad keys, which was previously
mapped to a generic provider_error (HTTP 502) instead of invalid_key (401).

Run from backend/:  .venv/Scripts/python -m unittest tests.test_gemini_errors -v
"""

import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# importing app.providers pulls in app.config -> pydantic settings; harmless.
from google.genai import errors as genai_errors

from app.providers.base import LLMError
from app.providers.gemini_provider import _error_reason, _raise_mapped, _safe_detail


def make_error(code: int, reason: str | None = None, message: str = "boom"):
    details = []
    if reason:
        details.append({"reason": reason})
    return genai_errors.ClientError(
        code=code,
        response_json={
            "error": {
                "code": code,
                "message": message,
                "status": "INVALID_ARGUMENT" if code == 400 else "UNKNOWN",
                "details": details,
            }
        },
    )


class TestErrorMapping(unittest.TestCase):
    def test_bad_key_400_invalid_argument_maps_to_invalid_key(self):
        exc = make_error(400, "API_KEY_INVALID", "API key not valid.")
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(exc, "secret-key-abc")
        self.assertEqual(ctx.exception.kind, "invalid_key")
        self.assertIn("rejected", ctx.exception.message)

    def test_401_maps_to_invalid_key(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(make_error(401), "k")
        self.assertEqual(ctx.exception.kind, "invalid_key")

    def test_403_maps_to_invalid_key(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(make_error(403), "k")
        self.assertEqual(ctx.exception.kind, "invalid_key")

    def test_429_maps_to_rate_limit(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(make_error(429), "k")
        self.assertEqual(ctx.exception.kind, "rate_limit")

    def test_resource_exhausted_reason_maps_to_rate_limit(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(make_error(400, "RESOURCE_EXHAUSTED"), "k")
        self.assertEqual(ctx.exception.kind, "rate_limit")

    def test_500_maps_to_provider_error_generic(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(make_error(500), "k")
        self.assertEqual(ctx.exception.kind, "provider_error")
        self.assertIn("experiencing issues", ctx.exception.message)

    def test_other_400_preserves_safe_diagnostics(self):
        exc = make_error(400, "INVALID_ARGUMENT", "model 'gemini-3.5-flash-lite' is not found")
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(exc, "secret-key-abc")
        self.assertEqual(ctx.exception.kind, "provider_error")
        msg = ctx.exception.message
        self.assertIn("HTTP 400", msg)
        self.assertIn("INVALID_ARGUMENT", msg)
        self.assertNotIn("secret-key-abc", msg)

    def test_non_api_error_wrapped_safely(self):
        with self.assertRaises(LLMError) as ctx:
            _raise_mapped(ValueError("weird"), "k")
        self.assertEqual(ctx.exception.kind, "provider_error")
        self.assertIn("ValueError", ctx.exception.message)


class TestModelRegistry(unittest.TestCase):
    def test_default_model_is_current(self):
        from app.providers import gemini_provider

        self.assertEqual(gemini_provider.default_model, "gemini-3.5-flash-lite")
        ids = {m.id for m in gemini_provider.models}
        self.assertIn(gemini_provider.default_model, ids)
        # retired models must not be offered
        for retired in ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"):
            self.assertNotIn(retired, ids)

    def test_provider_catalog_exposes_gemini_models(self):
        from app.providers import provider_catalog

        gemini = next(p for p in provider_catalog() if p["id"] == "gemini")
        self.assertEqual(gemini["default_model"], "gemini-3.5-flash-lite")
        self.assertTrue(all(not m["id"].startswith("gemini-2.") for m in gemini["models"]))


class TestHelpers(unittest.TestCase):
    def test_error_reason_extracts_first_reason(self):
        exc = make_error(400, "SOME_REASON")
        self.assertEqual(_error_reason(exc), "SOME_REASON")

    def test_error_reason_none_when_absent(self):
        self.assertIsNone(_error_reason(make_error(500)))

    def test_safe_detail_redacts_api_key(self):
        exc = make_error(400, "X", "key super-secret-value was invalid")
        detail = _safe_detail(exc, "super-secret-value")
        self.assertNotIn("super-secret-value", detail)
        self.assertIn("***", detail)


if __name__ == "__main__":
    unittest.main()
