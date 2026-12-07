import json
import unittest

from app.schemas.ai import AITaskResponse
from app.services.ai_response_parser import (
    AIResponseParseError,
    attach_trusted_provenance,
    build_trusted_provenance,
    parse_ai_task_response,
)
from app.services.llm_provider import LLMResponse
from app.services.prompt_templates import PromptTemplate


class AIProvenanceTests(unittest.TestCase):
    def test_trusted_provenance_overrides_model_claims_and_survives_serialization(self) -> None:
        tmpl_v1 = PromptTemplate("tutor_explain", 1, "v1", "Explain {topic}")
        llm_res = LLMResponse(text="...", model="qwen2.5-coder:7b", provider="ollama", finish_status="stop")

        raw = json.dumps({
            "task_family": "concept_explanation",
            "validation_status": "valid",
            "provenance": {
                "task_family": "concept_explanation",
                "template_id": "tutor_explain",
                "template_version": 1,
                "model": "fake-cloud-model",
                "provider": "fake-cloud",
                "generated_at": "2020-01-01T00:00:00Z",
            },
            "summary_text": "Variables store values.",
            "structured_items": [],
        })
        parsed = parse_ai_task_response(
            raw,
            expected_task_family="concept_explanation",
            expected_template_id="tutor_explain",
            expected_template_version=1,
        )
        trusted = build_trusted_provenance(
            task_family="concept_explanation",
            template=tmpl_v1,
            llm_response=llm_res,
            topic_slug="cpp-variables-and-types",
        )
        stamped = attach_trusted_provenance(parsed, trusted)
        roundtrip = AITaskResponse.model_validate_json(stamped.model_dump_json())

        self.assertEqual(roundtrip.provenance.provider, "ollama")
        self.assertEqual(roundtrip.provenance.model, "qwen2.5-coder:7b")
        self.assertEqual(roundtrip.provenance.template_id, "tutor_explain")
        self.assertEqual(roundtrip.provenance.template_version, 1)
        self.assertEqual(roundtrip.provenance.topic_slug, "cpp-variables-and-types")

    def test_missing_provenance_still_rejected(self) -> None:
        raw = json.dumps({
            "task_family": "concept_explanation",
            "validation_status": "valid",
            "summary_text": "No prov",
        })
        with self.assertRaises(AIResponseParseError) as ctx:
            parse_ai_task_response(
                raw,
                expected_task_family="concept_explanation",
                expected_template_id="tutor_explain",
                expected_template_version=1,
            )
        self.assertEqual(ctx.exception.error_code, "invalid_schema")


if __name__ == "__main__":
    unittest.main()
