"""Load optional local retrieval dependencies only when requested."""

from importlib import import_module

_MODULES = {
    "get_retriever": "retrievers",
    "get_splitter": "splitters",
    "get_embedding_model": "embeddings",
}
__all__ = list(_MODULES)


def __getattr__(name):
    if name not in _MODULES:
        raise AttributeError(name)
    return getattr(import_module(f".{_MODULES[name]}", __name__), name)
