"""Typed models for YAML-backed LLM runtime settings."""

from pathlib import Path

from pydantic import BaseModel, Field, model_validator

DEFAULT_LLM_SETTINGS_PATH = Path("./output/llm_settings.yaml")
DEFAULT_MODEL_NAME = "gpt-4o-mini"
DEFAULT_TEMPERATURE = 0.0
DEFAULT_MAX_ITERATIONS = 10
DEFAULT_SYSTEM_PROMPT = (
    "You are a helpful AI assistant. You can use tools to help answer questions. "
    "When you need to perform calculations, use the available calculator tools."
)


class ProviderSettings(BaseModel):
    """A single LLM provider entry from the YAML settings file."""

    id: str
    name: str
    priority: int = 0
    base_url: str = ""
    api_key: str = ""
    model: str = DEFAULT_MODEL_NAME
    enabled: bool = True


class LlmSettingsFile(BaseModel):
    """Complete YAML-backed LLM settings."""

    temperature: float = DEFAULT_TEMPERATURE
    max_iterations: int = DEFAULT_MAX_ITERATIONS
    system_prompt: str = DEFAULT_SYSTEM_PROMPT
    providers: list[ProviderSettings] = Field(default_factory=list)

    @model_validator(mode="after")
    def sort_providers(self) -> "LlmSettingsFile":
        """Keep providers sorted by ascending priority for deterministic use."""
        provider_ids = [provider.id for provider in self.providers]
        if len(provider_ids) != len(set(provider_ids)):
            raise ValueError("Provider IDs must be unique")
        for provider in self.providers:
            if provider.enabled and not provider.api_key.strip():
                raise ValueError(
                    f"Provider '{provider.id}' is enabled but has no API key"
                )
        self.providers = sorted(self.providers, key=lambda provider: provider.priority)
        return self

    def default_provider(self) -> ProviderSettings:
        """Return the highest-priority enabled provider, or a safe default."""
        for provider in self.providers:
            if provider.enabled:
                return provider
        return ProviderSettings(
            id="default",
            name="Default Provider",
            model=DEFAULT_MODEL_NAME,
        )

    def provider_by_id(self, provider_id: str) -> ProviderSettings | None:
        """Return a provider by ID when it exists in the settings file."""
        for provider in self.providers:
            if provider.id == provider_id:
                return provider
        return None
