"""One admission path for prompts, presets, and existing-session turns."""

import jsonschema

from self_healing.models import HarnessError, digest


class TriggerIngress:
    def __init__(self, settings, sessions):
        self.settings, self.sessions = settings, sessions

    async def submit(self, envelope, actor, scope, key):
        trigger_id = envelope.trigger_id or self.settings.default_trigger
        trigger = self.settings.triggers.get(trigger_id)
        if not trigger or (trigger.scopes and scope not in trigger.scopes):
            raise HarnessError("NOT_FOUND", "Trigger unavailable", 404)
        inputs = {**trigger.defaults, **envelope.inputs}
        try:
            jsonschema.validate(inputs, trigger.inputs_schema)
        except jsonschema.ValidationError as exc:
            raise HarnessError(
                "VALIDATION_ERROR", "Trigger inputs do not match schema", 422
            ) from exc
        forbidden = {"scope", "model", "sources", "sql", "url", "command", "skills", "budget"}
        if forbidden.intersection(envelope.inputs):
            raise HarnessError("ACCESS_DENIED", "Inputs cannot override server grants", 403)
        prompt = envelope.prompt or trigger.prompt
        if not prompt.strip():
            raise HarnessError("VALIDATION_ERROR", "A prompt or preset workflow is required", 422)
        snapshot = {
            "trigger_id": trigger_id,
            "trigger_version": trigger.version,
            "domain": trigger.domain,
            "domain_version": "1",
            "model": self.settings.model,
            "prompt": prompt,
            "inputs": inputs,
            "sources": list(trigger.sources),
            "source_configs": {
                name: self.settings.sources[name].model_dump(mode="json")
                for name in trigger.sources
            },
            "skills": list(trigger.skills),
            "budget": self.settings.budget.model_dump(),
            "settings_version": digest(self.settings.model_dump(mode="json")),
            "session_id": str(envelope.session_id) if envelope.session_id else None,
            "artifact_refs": [str(ref) for ref in envelope.artifact_refs],
            "source_event_id": envelope.source_event_id,
        }
        return await self.sessions.admit(snapshot, actor, scope, key)
