"""Shared model pricing table and cost computation."""

MODEL_PRICING: dict[str, dict[str, float]] = {
    "gpt-4o": {"prompt": 5.00, "completion": 15.00},
    "gpt-4o-mini": {"prompt": 0.15, "completion": 0.60},
    "gpt-4-turbo": {"prompt": 10.00, "completion": 30.00},
}

_FALLBACK_PREFIXES = [
    ("gpt-4o-mini", "gpt-4o-mini"),
    ("gpt-4-turbo", "gpt-4-turbo"),
    ("gpt-4o", "gpt-4o"),
]


def compute_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    pricing = MODEL_PRICING.get(model)
    if pricing is None:
        for prefix, key in _FALLBACK_PREFIXES:
            if model.startswith(prefix):
                pricing = MODEL_PRICING[key]
                break
    if pricing is None:
        pricing = {"prompt": 10.0, "completion": 30.0}
    cost = (
        prompt_tokens * pricing["prompt"]
        + completion_tokens * pricing["completion"]
    ) / 1_000_000
    return round(cost, 6)
