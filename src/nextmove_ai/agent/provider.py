"""Provider-independent structured decisions and an OpenAI Responses adapter."""

import json
from dataclasses import dataclass, field
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError

from .models import Error, Usage

_ENDPOINT = "https://api.openai.com/v1/responses"
_OUTPUT_LIMIT = 600


class AgentError(Exception):
    def __init__(self, error: Error, usage: Usage | None = None) -> None:
        super().__init__(error.message)
        self.error = error
        self.usage = usage or Usage()


def structured_schema(output: type[BaseModel]) -> dict:
    schema = output.model_json_schema()

    def tighten(value):
        if isinstance(value, dict):
            value.pop("default", None)
            if value.get("type") == "object" and "properties" in value:
                value["additionalProperties"] = False
                value["required"] = list(value["properties"])
            for item in value.values():
                tighten(item)
        elif isinstance(value, list):
            for item in value:
                tighten(item)

    tighten(schema)
    return schema


@dataclass(frozen=True)
class ModelRequest[T: BaseModel]:
    instructions: str
    context: dict
    output_type: type[T]

    def input_text(self) -> str:
        return json.dumps(self.context, ensure_ascii=False, separators=(",", ":"))

    def reservation(self) -> int:
        """Reserve UTF-8 bytes as a conservative token proxy plus framing and output."""
        schema = json.dumps(structured_schema(self.output_type), ensure_ascii=False)
        return (
            len((self.instructions + self.input_text() + schema).encode())
            + 768
            + _OUTPUT_LIMIT
        )


class Reasoner(Protocol):
    name: str

    async def decide[T: BaseModel](
        self, request: ModelRequest[T]
    ) -> tuple[T, Usage]: ...


def _invalid(message: str, usage: Usage | None = None) -> AgentError:
    return AgentError(Error(code="invalid_model_output", message=message), usage)


@dataclass(frozen=True)
class OpenAIReasoner:
    client: httpx.AsyncClient
    api_key: str = field(repr=False)
    name: str
    provider = "openai"

    async def decide[T: BaseModel](self, request: ModelRequest[T]) -> tuple[T, Usage]:
        try:
            response = await self.client.post(
                _ENDPOINT,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "model": self.name,
                    "store": False,
                    "max_output_tokens": _OUTPUT_LIMIT,
                    "instructions": request.instructions,
                    "input": request.input_text(),
                    "text": {
                        "format": {
                            "type": "json_schema",
                            "strict": True,
                            "name": request.output_type.__name__,
                            "schema": structured_schema(request.output_type),
                        }
                    },
                },
                follow_redirects=False,
            )
        except httpx.RequestError:
            raise AgentError(
                Error(
                    code="provider_connection",
                    message="The reasoning provider did not return a response.",
                ),
                Usage(complete=False),
            ) from None
        if response.status_code == 429:
            raise AgentError(
                Error(
                    code="provider_rate_limit",
                    message="The reasoning provider rate limited the request.",
                    retryable=True,
                )
            )
        if not response.is_success:
            raise AgentError(
                Error(
                    code="provider_http",
                    message=f"The reasoning provider returned HTTP {response.status_code}.",
                ),
                Usage(complete=response.status_code < 500),
            )
        try:
            envelope = response.json()
            metrics = envelope["usage"]
            usage = Usage(
                input_tokens=metrics["input_tokens"],
                output_tokens=metrics["output_tokens"],
            )
        except (ValueError, KeyError, TypeError):
            raise _invalid(
                "The provider returned no usable token accounting.",
                Usage(complete=False),
            ) from None

        if envelope.get("status") != "completed":
            raise _invalid(
                "The reasoning provider did not complete the structured response.",
                usage,
            )
        try:
            blocks = [
                block["text"]
                for item in envelope["output"]
                if item["type"] == "message"
                for block in item["content"]
                if block["type"] == "output_text"
            ]
            if len(blocks) != 1:
                raise ValueError
            return request.output_type.model_validate_json(blocks[0]), usage
        except (ValidationError, ValueError, KeyError, TypeError):
            raise _invalid(
                "The reasoning provider returned an invalid structured decision.", usage
            ) from None


def hosted_configuration() -> tuple[str, str]:
    """An explicit operator approval and finite run budget are required before I/O."""
    from os import getenv

    provider = getenv("NEXTMOVE_LLM_PROVIDER", "openai").strip().lower()
    if provider != "openai":
        raise ValueError(
            f"The configured provider '{provider}' is unsupported by this build."
        )
    model = getenv("NEXTMOVE_LLM_MODEL", "").strip()
    key = getenv("NEXTMOVE_LLM_API_KEY", "").strip()
    if (
        not model
        or not key
        or getenv("NEXTMOVE_AGENT_HOSTED_APPROVED", "").strip().lower() != "true"
    ):
        raise ValueError(
            "Hosted model, server key and explicit operator approval are required."
        )
    return model, key
