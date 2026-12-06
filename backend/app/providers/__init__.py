from app.providers import anthropic_provider, gemini_provider, openai_provider
from app.providers.base import LLMProvider, ModelInfo

_PROVIDERS: list[LLMProvider] = [openai_provider, anthropic_provider, gemini_provider]

REGISTRY: dict[str, LLMProvider] = {p.id: p for p in _PROVIDERS}


def get_provider(provider_id: str) -> LLMProvider | None:
    return REGISTRY.get(provider_id)


def provider_catalog() -> list[dict]:
    return [
        {
            "id": p.id,
            "name": p.name,
            "default_model": p.default_model,
            "models": [{"id": m.id, "label": m.label} for m in p.models],
        }
        for p in _PROVIDERS
    ]


__all__ = ["REGISTRY", "ModelInfo", "get_provider", "provider_catalog"]
