from dataclasses import dataclass
from string import Formatter


class PromptTemplateNotFoundError(LookupError):
    """Raised when a prompt template ID or version is not registered."""


class PromptRenderError(ValueError):
    """Raised when prompt template rendering fails due to missing variables."""


@dataclass(frozen=True)
class PromptTemplate:
    template_id: str
    version: int
    description: str
    template_text: str

    def render(self, **variables: object) -> str:
        required = {
            fname
            for _, fname, _, _ in Formatter().parse(self.template_text)
            if fname is not None
        }
        missing = required - set(variables.keys())
        if missing:
            raise PromptRenderError(
                f"Missing variables for '{self.template_id}' v{self.version}: {sorted(missing)}"
            )
        return self.template_text.format(**variables) if required else self.template_text


class PromptTemplateRegistry:
    """In-memory, source-controlled registry of immutable versioned prompt templates."""

    def __init__(self) -> None:
        self._templates: dict[str, dict[int, PromptTemplate]] = {}

    def register(self, template: PromptTemplate) -> None:
        versions = self._templates.setdefault(template.template_id, {})
        if template.version in versions:
            raise ValueError(
                f"Prompt template '{template.template_id}' v{template.version} is already registered and immutable."
            )
        versions[template.version] = template

    def get(self, template_id: str, version: int | None = None) -> PromptTemplate:
        versions = self._templates.get(template_id)
        if not versions:
            raise PromptTemplateNotFoundError(f"Unknown prompt template_id: '{template_id}'")
        if version is None:
            latest_ver = max(versions.keys())
            return versions[latest_ver]
        tmpl = versions.get(version)
        if tmpl is None:
            raise PromptTemplateNotFoundError(
                f"Unsupported version {version} for prompt template '{template_id}'"
            )
        return tmpl


prompt_registry = PromptTemplateRegistry()
prompt_registry.register(
    PromptTemplate(
        template_id="ai_diagnostic",
        version=1,
        description="Minimal diagnostic prompt to verify local Ollama generation.",
        template_text="Reply with the single word: OK.",
    )
)
