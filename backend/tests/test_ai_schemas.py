import unittest
from datetime import datetime, timezone
from pydantic import ValidationError

from app.schemas.ai import AIProvenance, AITaskRequest, AITaskResponse


class AISchemaTests(unittest.TestCase):
    def test_valid_request_and_response_with_provenance(self) -> None:
        req = AITaskRequest(
            task_family="concept_explanation",
            template_id="tutor_explain",
            template_version=2,
            language_slug="python",
            topic_slug="python-variables-and-types",
            input_text="Explain dynamic typing.",
        )
        self.assertEqual(req.template_version, 2)

        prov = AIProvenance(
            task_family="concept_explanation",
            template_id="tutor_explain",
            template_version=2,
            model="qwen2.5-coder:7b",
            provider="ollama",
            generated_at=datetime.now(timezone.utc),
            topic_slug="python-variables-and-types",
        )
        resp = AITaskResponse(
            task_family="concept_explanation",
            validation_status="valid",
            provenance=prov,
            summary_text="Variables bind names to objects.",
            structured_items=["Dynamic typing", "Type hints"],
        )
        self.assertEqual(resp.validation_status, "valid")
        self.assertEqual(resp.provenance.template_version, 2)

    def test_rejects_invalid_family_enum_bounds_and_extra_fields(self) -> None:
        with self.assertRaises(ValidationError):
            AITaskRequest(
                task_family="unknown_family",  # type: ignore[arg-type]
                template_id="t",
                template_version=1,
                input_text="hi",
            )
        with self.assertRaises(ValidationError):
            AITaskRequest(
                task_family="hint_generation",
                template_id="t",
                template_version=1,
                language_slug="rust",  # type: ignore[arg-type]
                input_text="hi",
            )
        with self.assertRaises(ValidationError):
            AITaskRequest(
                task_family="hint_generation",
                template_id="t",
                template_version=0,
                input_text="x" * 4001,
            )
        with self.assertRaises(ValidationError):
            AITaskRequest(
                task_family="hint_generation",
                template_id="t",
                template_version=1,
                input_text="hi",
                unexpected="forbid",  # type: ignore[call-arg]
            )


if __name__ == "__main__":
    unittest.main()
