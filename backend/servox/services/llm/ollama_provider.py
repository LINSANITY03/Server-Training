import logging
from .base import LLMProvider, LLMProviderError
import json
import requests

logger = logging.getLogger(__name__)


class OllamaProvider(LLMProvider):
    def __init__(self, model, base_url):
        self.model = model
        self.base_url = base_url

    @property
    def generation_metadata(self):
        return self._generation_metadata.copy()
    
    @staticmethod
    def _ns_to_ms(value):
        if value is None:
            return None
        return round(value / 1_000_000, 2)
    
    def stream_chat(self, messages):
        # Reset metadata for every generation.
        self._generation_metadata = {
            "provider": "ollama",
            "model": self.model,
            "usage": {
                "prompt_tokens": None,
                "completion_tokens": None,
                "total_tokens": None,
            },
            "server_timings_ms": {
                "total_duration": None,
                "load_duration": None,
                "prompt_eval_duration": None,
                "eval_duration": None,
            },
        }

        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "stream": True,
                },
                stream=True,
                timeout=60,
            )
            resp.raise_for_status()

        except requests.RequestException as exc:
            logger.exception("Ollama stream_chat request failed")
            raise LLMProviderError(
                "Failed to reach the language model service."
            ) from exc

        try:
            for line in resp.iter_lines():
                if not line:
                    continue

                try:
                    chunk = json.loads(line)
                except json.JSONDecodeError:
                    logger.warning(
                        "Skipping malformed Ollama chunk: %r", line
                    )
                    continue

                if content := chunk.get("message", {}).get("content"):
                    yield content

                if chunk.get("done"):
                    if chunk.get("error"):
                        raise LLMProviderError(chunk["error"])

                    # Capture statistics from Ollama's final chunk.
                    prompt_tokens = chunk.get("prompt_eval_count")
                    completion_tokens = chunk.get("eval_count")

                    self._generation_metadata = {
                        "provider": "ollama",
                        "model": chunk.get("model", self.model),
                        "usage": {
                            "prompt_tokens": prompt_tokens,
                            "completion_tokens": completion_tokens,
                            "total_tokens": (
                                prompt_tokens + completion_tokens
                                if prompt_tokens is not None
                                and completion_tokens is not None
                                else None
                            ),
                        },
                        "server_timings_ms": {
                            "total_duration": self._ns_to_ms(
                                chunk.get("total_duration")
                            ),
                            "load_duration": self._ns_to_ms(
                                chunk.get("load_duration")
                            ),
                            "prompt_eval_duration": self._ns_to_ms(
                                chunk.get("prompt_eval_duration")
                            ),
                            "eval_duration": self._ns_to_ms(
                                chunk.get("eval_duration")
                            ),
                        },
                    }
                    break

        finally:
            resp.close()

    def structured_chat(self, messages, schema):
        try:
            resp = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model,
                    "messages": messages,
                    "format": schema,
                    "stream": False,
                },
                timeout=60,
            )
            resp.raise_for_status()

            return json.loads(resp.json()["message"]["content"])
        
        except (requests.RequestException, KeyError, json.JSONDecodeError) as exc:
            logger.exception("Ollama structured_chat failed")
            raise LLMProviderError(
                "Failed to get a structured evaluation from the model."
            ) from exc
