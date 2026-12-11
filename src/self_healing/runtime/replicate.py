"""Scoped compatibility with nullable versions in Replicate prediction responses.

The locked SDK requires a string version. Keep its other validation and polling
behavior while accepting the null version returned by some hosted models.
https://github.com/replicate/replicate-python/blob/1.0.7/replicate/prediction.py
"""

from langchain_replicate import ChatReplicate
from replicate.prediction import Prediction

from self_healing.models import HarnessError


class NullableVersionPrediction(Prediction):
    version: str | None = ...

    @classmethod
    def from_response(cls, client, response):
        prediction = cls(**response.json())
        prediction._client = client
        return prediction

    def _update(self, response):
        updated = self.from_response(self._client, response)
        for name, value in updated.dict().items():
            setattr(self, name, value)

    def reload(self):
        self._update(self._client._request("GET", f"/v1/predictions/{self.id}"))

    async def async_reload(self):
        self._update(await self._client._async_request("GET", f"/v1/predictions/{self.id}"))

    def cancel(self):
        self._update(self._client._request("POST", f"/v1/predictions/{self.id}/cancel"))

    async def async_cancel(self):
        self._update(await self._client._async_request("POST", f"/v1/predictions/{self.id}/cancel"))


class ReplicateChatModel(ChatReplicate):
    def _create_prediction_input(self, messages, stream, stop, **kwargs):
        if kwargs.get("tools") and not {"messages", "tools"}.issubset(self._input_properties):
            raise HarnessError(
                "CAPABILITY_UNAVAILABLE",
                "Configured Replicate model does not expose native tool calling; "
                "select a chat model with messages and tools inputs.",
                503,
            )
        return super()._create_prediction_input(messages, stream, stop, **kwargs)

    def _prediction_request(self, input_):
        identifier = self._identifier
        body = {"input": input_}
        if identifier.version == "deployment":
            path = f"/v1/deployments/{identifier.owner}/{identifier.name}/predictions"
        elif identifier.version:
            path = "/v1/predictions"
            body["version"] = identifier.version
        else:
            path = f"/v1/models/{identifier.owner}/{identifier.name}/predictions"
        return path, body

    def _create_prediction(self, input_):
        path, body = self._prediction_request(input_)
        response = self._client._request("POST", path, json=body)
        return NullableVersionPrediction.from_response(self._client, response)

    async def _async_create_prediction(self, input_):
        path, body = self._prediction_request(input_)
        response = await self._client._async_request("POST", path, json=body)
        return NullableVersionPrediction.from_response(self._client, response)
