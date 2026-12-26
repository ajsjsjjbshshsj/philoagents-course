"""Keep the offline course ingestion stack out of the chat service."""

__all__ = ["LongTermMemoryCreator", "LongTermMemoryRetriever"]


def __getattr__(name):
    if name in __all__:
        from . import long_term_memory

        return getattr(long_term_memory, name)
    raise AttributeError(name)
