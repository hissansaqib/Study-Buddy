import unittest

from app.api.ai import run_ai_diagnostic_test
from app.services.llm_provider import LLMAvailabilityStatus, LLMRequest, LLMResponse
from app.services.prompt_templates import (
    PromptRenderError,
    PromptTemplate,
    PromptTemplateNotFoundError,
    PromptTemplateRegistry,
    prompt_registry,
)


class _CapturingProvider:
    def __init__(self) -> None:
        self.last_prompt: str | None = None

    def is_available(self) -> bool:
        return True

    def check_status(self) -> LLMAvailabilityStatus:
        return LLMAvailabilityStatus("ready", True, True, "ok")

    def generate(self, request: LLMRequest) -> LLMResponse:
        self.last_prompt = request.prompt
        return LLMResponse(text="OK", model="qwen2.5-coder:7b", provider="ollama", finish_status="stop")


class PromptTemplateTests(unittest.TestCase):
    def test_diagnostic_template_registered_and_deterministic(self) -> None:
        t1 = prompt_registry.get("ai_diagnostic", version=1)
        t_default = prompt_registry.get("ai_diagnostic")
        self.assertEqual(t1, t_default)
        self.assertEqual(t1.template_id, "ai_diagnostic")
        self.assertEqual(t1.version, 1)
        self.assertEqual(t1.render(), t1.render())

    def test_unknown_id_version_and_missing_vars(self) -> None:
        with self.assertRaises(PromptTemplateNotFoundError):
            prompt_registry.get("nonexistent_template")
        with self.assertRaises(PromptTemplateNotFoundError):
            prompt_registry.get("ai_diagnostic", version=99)

        reg = PromptTemplateRegistry()
        reg.register(PromptTemplate("greet", 1, "Greeting", "Hello {name}"))
        self.assertEqual(reg.get("greet").render(name="Ada"), "Hello Ada")
        with self.assertRaises(PromptRenderError):
            reg.get("greet").render()

    def test_version_coexistence_and_immutability(self) -> None:
        reg = PromptTemplateRegistry()
        reg.register(PromptTemplate("sample", 1, "v1", "Prompt v1"))
        reg.register(PromptTemplate("sample", 2, "v2", "Prompt v2"))
        self.assertEqual(reg.get("sample", version=1).render(), "Prompt v1")
        self.assertEqual(reg.get("sample", version=2).render(), "Prompt v2")
        self.assertEqual(reg.get("sample").version, 2)
        with self.assertRaises(ValueError):
            reg.register(PromptTemplate("sample", 1, "dup", "Overwrite"))

    def test_diagnostic_endpoint_uses_registered_template(self) -> None:
        provider = _CapturingProvider()
        res = run_ai_diagnostic_test(provider=provider)
        self.assertTrue(res.success)
        self.assertEqual(provider.last_prompt, prompt_registry.get("ai_diagnostic", version=1).render())


if __name__ == "__main__":
    unittest.main()
