"""Conservative character estimates. No remote tokenizer or additional inference."""
from retrieval.models import SMALL_MODEL_OVERVIEW, OverviewBudget


async def evidence_chars(provider, question: str = "") -> int | None:
    get_window = getattr(provider, "context_window", None)
    if not get_window:
        return None
    tokens = await get_window()
    if not tokens:
        return None
    # Reserve space for schema, system instruction, XML overhead and model output.
    reserve = min(3072, tokens // 2) + min(1536, tokens // 3)
    return max(0, (tokens - reserve) * 2 - len(question))


async def overview_budget(provider, question: str = "") -> OverviewBudget:
    budget = getattr(provider, "overview_budget", SMALL_MODEL_OVERVIEW)
    room = await evidence_chars(provider, question)
    if room is None:
        return budget
    return budget._replace(chars=min(budget.chars, max(256, room)),
                           chunks=min(budget.chunks, max(1, room // 400)))


def hints(model: str, prompt: str) -> str:
    if model.lower().startswith("qwen"):
        return prompt + "\nUse short, literal statements. Copy evidence IDs exactly. Omit reasoning and code fences."
    if model.lower().startswith("gemini"):
        return prompt + "\nKeep distinct claims separate. Use only supplied evidence IDs and preserve qualifiers."
    return prompt
