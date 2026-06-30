"""Retired merge-first retrieval path."""


async def merge_retrieved_info(*args, **kwargs):
    raise NotImplementedError("merge_retrieved_info is retired; use retrieval_selection")


__all__ = ["merge_retrieved_info"]
