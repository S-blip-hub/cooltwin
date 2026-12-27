"""Minimal client for any OpenAI-compatible chat endpoint (Gemini, OpenAI, Groq, a local Ollama server ...).

Set three environment variables; the key is never written to disk:
    LLM_BASE_URL   e.g. https://generativelanguage.googleapis.com/v1beta/openai  or  http://localhost:11434/v1
    LLM_MODEL      the model name your provider lists
    LLM_API_KEY    not needed for a local server
The time limit is long because a local server loads the model into memory on the first question.
"""
from __future__ import annotations
import json, os, urllib.error, urllib.request


class LLMError(RuntimeError):
    pass


class ChatModel:
    def __init__(self, base_url: str, model: str, key: str = "", timeout: float = 240):
        self.url, self.model, self.key, self.timeout = base_url.rstrip("/") + "/chat/completions", model, key, timeout

    @classmethod
    def from_env(cls) -> "ChatModel | None":
        url, model = os.getenv("LLM_BASE_URL"), os.getenv("LLM_MODEL")
        return cls(url, model, os.getenv("LLM_API_KEY", "")) if url and model else None

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        body = {"model": self.model, "messages": messages, "temperature": 0}
        if tools:
            body["tools"] = tools
        head = {"Content-Type": "application/json", **({"Authorization": f"Bearer {self.key}"} if self.key else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(self.url, json.dumps(body).encode(), head),
                                        timeout=self.timeout) as r:
                return json.load(r)["choices"][0]["message"]
        except urllib.error.HTTPError as e:
            raise LLMError(f"model server answered {e.code}: {e.read()[:300].decode(errors='replace')}") from None
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, ValueError) as e:
            raise LLMError(f"could not get an answer from the model server: {e}") from None
