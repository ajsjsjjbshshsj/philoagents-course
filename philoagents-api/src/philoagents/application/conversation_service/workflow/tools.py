from functools import lru_cache
from typing import Annotated

from langchain_core.tools import tool
from langgraph.prebuilt import InjectedState

from philoagents.application.rag.english import context
from philoagents.config import settings
from philoagents.domain.cast import PORTRAITS


@lru_cache(maxsize=1)
def _atlas():
    from philoagents.application.rag.retrievers import get_retriever

    return get_retriever(
        embedding_model_id=settings.RAG_TEXT_EMBEDDING_MODEL_ID,
        k=settings.RAG_TOP_K,
        device=settings.RAG_DEVICE,
    )


@tool
def retrieve_philosopher_context(query: str, state: Annotated[dict, InjectedState]) -> str:
    """Look up the current philosopher's ideas or works if more background is needed.

    For clarification or small talk, answer directly. Otherwise prefer a short
    English concept or work title when searching the English sources.
    """
    speaker = state.get("philosopher_id")
    if speaker not in PORTRAITS:
        if settings.EMBEDDING_PROVIDER == "siliconflow":
            # Course-only characters use a separate 384-dimensional Atlas index.
            return "当前角色没有可用的检索资料。不要捏造出处。"
        return "\n\n".join(doc.page_content for doc in _atlas().invoke(query))

    return context(speaker, query) or "没有匹配的资料。不要捏造出处。"


def get_tools():
    return [retrieve_philosopher_context]
