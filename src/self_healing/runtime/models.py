"""Resolve provider-specific adapters from the admitted model identifier."""

import os
import re

from self_healing.runtime.ollama import OllamaChatModel
from self_healing.runtime.replicate import ReplicateChatModel


def resolve_model(identifier: str):
    if identifier.startswith("ollama:"):
        model = identifier.removeprefix("ollama:")
        if not model.strip():
            raise ValueError("Ollama requires a model name, such as ollama:gemma4:12b")
        think = os.environ.get("OLLAMA_THINK", "false").lower()
        if think not in {"true", "false"}:
            raise ValueError("OLLAMA_THINK must be true or false")
        return OllamaChatModel(
            model=model,
            base_url=os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
            num_ctx=int(os.environ.get("OLLAMA_NUM_CTX", "16384")),
            num_predict=int(os.environ.get("OLLAMA_NUM_PREDICT", "2048")),
            reasoning=think == "true",
        )
    if not identifier.startswith("replicate:"):
        return identifier
    model = identifier.removeprefix("replicate:")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+(?::[\w.-]+)?", model):
        raise ValueError("Replicate model must use replicate:owner/name[:version]")
    if not os.environ.get("REPLICATE_API_TOKEN", "").strip():
        raise ValueError("Set REPLICATE_API_TOKEN to use a Replicate model")
    # https://github.com/ibm-granite-community/langchain-replicate#tool-calling
    return ReplicateChatModel(model=model)
