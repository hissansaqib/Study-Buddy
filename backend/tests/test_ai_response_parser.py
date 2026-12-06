import json
import unittest

from app.schemas.ai import AITaskResponse
from app.services.ai_response_parser import AIResponseParseError, parse_ai_task_response


def _valid_payload(**overrides) -> dict:
    base = {
        "task_family": "concept_explanation",
        "validation_status": "valid",
        "provenance": {
            "task_family": "concept_explanation",
            "template_id": "tutor_explain",
            "template_version": 1,
            "model": "qwen2.5-coder:7b",
            "provider": "ollama",
            "generated_at": "2026-12-06T12:00:00Z",
        },
        "summary_text": "Variables store values.",
        "structured_items": ["Name", "Type"],
    }
    base.update(overrides)
    return base


class AIResponseParserTests(unittest.TestCase):
    def _parse(self, raw: str) -> AITaskResponse:
        return parse_ai_task_response(
            raw,
            expected_task_family="concept_explanation",
            expected_template_id="tutor_explain",
            expected_template_version=1,
        )

    def test_valid_json_and_fenced_json(self) -> None:
        raw = json.dumps(_valid_payload())
        r1 = self._parse(raw)
        self.assertIsInstance(r1, AITaskResponse)
        self.assertEqual(r1.summary_text, "Variables store values.")

        fenced = f"```json\n{raw}\n```"
        r2 = self._parse(fenced)
        self.assertEqual(r2, r1)

    def test_invalid_json_cases_and_no_raw_leak(self) -> None:
        secret = "SECRET_RAW_MODEL_TEXT"
        for raw, expected_code in [
            ("", "invalid_output"),
            ("   \n ", "invalid_output"),
            (f"{{bad {secret}", "invalid_json"),
            ('{"task_family": "concept_explanation"', "invalid_json"),
            (f"Here is your answer {secret}: " + json.dumps(_valid_payload()), "invalid_json"),
            ("[]", "invalid_json"),
        ]:
            with self.assertRaises(AIResponseParseError) as ctx:
                self._parse(raw)
            self.assertEqual(ctx.exception.error_code, expected_code)
            self.assertNotIn(secret, ctx.exception.message)

    def test_schema_and_provenance_mismatches(self) -> None:
        no_prov = _valid_payload()
        del no_prov["provenance"]
        with self.assertRaises(AIResponseParseError) as c1:
            self._parse(json.dumps(no_prov))
        self.assertEqual(c1.exception.error_code, "invalid_schema")

        extra = _valid_payload(extra_field="nope")
        with self.assertRaises(AIResponseParseError) as c2:
            self._parse(json.dumps(extra))
        self.assertEqual(c2.exception.error_code, "invalid_schema")

        wrong_family = _valid_payload(task_family="hint_generation")
        with self.assertRaises(AIResponseParseError) as c3:
            self._parse(json.dumps(wrong_family))
        self.assertEqual(c3.exception.error_code, "task_family_mismatch")

        wrong_tpl = _valid_payload()
        wrong_tpl["provenance"]["template_id"] = "other_tpl"
        with self.assertRaises(AIResponseParseError) as c4:
            self._parse(json.dumps(wrong_tpl))
        self.assertEqual(c4.exception.error_code, "provenance_mismatch")

        wrong_ver = _valid_payload()
        wrong_ver["provenance"]["template_version"] = 2
        with self.assertRaises(AIResponseParseError) as c5:
            self._parse(json.dumps(wrong_ver))
        self.assertEqual(c5.exception.error_code, "provenance_mismatch")


if __name__ == "__main__":
    unittest.main()
