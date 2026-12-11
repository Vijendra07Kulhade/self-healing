"""Preserve tool-result identity in the native Ollama message format."""

from langchain_core.messages import AIMessage, ToolMessage
from langchain_ollama import ChatOllama


class OllamaChatModel(ChatOllama):
    def _convert_messages_to_ollama_messages(self, messages):
        converted = super()._convert_messages_to_ollama_messages(messages)
        names = {
            call["id"]: call["name"]
            for message in messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        }
        # https://docs.ollama.com/capabilities/tool-calling
        for message, payload in zip(messages, converted, strict=True):
            if isinstance(message, ToolMessage):
                name = message.name or names.get(message.tool_call_id)
                if name:
                    payload["tool_name"] = name
        return converted
