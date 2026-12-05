"""Resolve provider-specific adapters from the admitted model identifier."""

import os
import re

from langchain_replicate import ChatReplicate


def resolve_model(identifier: str):
    if not identifier.startswith("replicate:"):
        return identifier
    model = identifier.removeprefix("replicate:")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+(?::[\w.-]+)?", model):
        raise ValueError("Replicate model must use replicate:owner/name[:version]")
    if not os.environ.get("REPLICATE_API_TOKEN", "").strip():
        raise ValueError("Set REPLICATE_API_TOKEN to use a Replicate model")
    # https://github.com/ibm-granite-community/langchain-replicate#tool-calling
    return ChatReplicate(model=model)
