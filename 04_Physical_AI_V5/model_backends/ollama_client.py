"""Minimal client for a local Ollama server (https://ollama.com), standard library only.

Uses POST /api/chat with ``stream: true`` (newline-delimited JSON) and ``format``
set to a JSON schema, so that the server constrains decoding to that schema.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Dict, Iterator, List, Optional


class ModelServerError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, base_url: Optional[str] = None, timeout_s: float = 600.0) -> None:
        self.base_url = (base_url or os.getenv("OLLAMA_HOST_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.timeout_s = timeout_s

    def _open(self, path: str, payload: Optional[Dict[str, object]] = None, timeout: Optional[float] = None):
        data = None if payload is None else json.dumps(payload).encode()
        req = urllib.request.Request(self.base_url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            return urllib.request.urlopen(req, timeout=timeout or self.timeout_s)
        except urllib.error.HTTPError as e:
            raise ModelServerError(f"{path}: HTTP {e.code} {e.read()[:200]!r}") from e
        except (urllib.error.URLError, OSError) as e:
            raise ModelServerError(f"cannot reach model server at {self.base_url}: {e}") from e

    # ------------------------------------------------------------ management
    def version(self) -> str:
        with self._open("/api/version", timeout=5) as r:
            return json.loads(r.read())["version"]

    def models(self) -> Dict[str, Dict[str, object]]:
        with self._open("/api/tags", timeout=30) as r:
            return {m["name"]: m for m in json.loads(r.read()).get("models", [])}

    def has_model(self, name: str) -> bool:
        names = self.models()
        return name in names or (":" not in name and name + ":latest" in names)

    def show(self, name: str) -> Dict[str, object]:
        with self._open("/api/show", {"model": name}, timeout=60) as r:
            return json.loads(r.read())

    def supports_thinking(self, name: str) -> bool:
        try:
            return "thinking" in (self.show(name).get("capabilities") or [])
        except ModelServerError:
            return False

    def pull(self, name: str, progress=None) -> None:
        with self._open("/api/pull", {"model": name, "stream": True}, timeout=24 * 3600) as r:
            for line in r:
                if not line.strip():
                    continue
                msg = json.loads(line)
                if "error" in msg:
                    raise ModelServerError(f"pull {name}: {msg['error']}")
                if progress:
                    progress(msg)

    # ------------------------------------------------------------ generation
    def chat_stream(self, model: str, messages: List[Dict[str, str]], schema: Optional[Dict[str, object]] = None,
                    options: Optional[Dict[str, object]] = None, think: Optional[bool] = None) -> "ChatStream":
        payload: Dict[str, object] = {"model": model, "messages": messages, "stream": True,
                                      "options": {"temperature": 0, "seed": 7, **(options or {})}}
        if schema is not None:
            payload["format"] = schema
        if think is not None:
            payload["think"] = think
        return ChatStream(self._open("/api/chat", payload))

    def chat_json(self, model: str, messages: List[Dict[str, str]], schema: Dict[str, object],
                  options: Optional[Dict[str, object]] = None, think: Optional[bool] = None) -> Dict[str, object]:
        """One constrained reply, parsed. Returns {'data': parsed or None, 'text': raw, 'stats': {...}}."""
        stream = self.chat_stream(model, messages, schema, options, think)
        text = "".join(stream)
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        return {"data": data, "text": text, "stats": stream.stats}


class ChatStream:
    """Iterator over content pieces of one streamed reply. ``stats`` is filled when the stream ends."""

    def __init__(self, response) -> None:
        self._response = response
        self.stats: Dict[str, object] = {}
        self.chunks = 0
        self.closed = False

    def __iter__(self) -> Iterator[str]:
        return self

    def __next__(self) -> str:
        while True:
            if self.closed:
                raise StopIteration
            line = self._response.readline()
            if not line:
                self.close()
                raise StopIteration
            if not line.strip():
                continue
            msg = json.loads(line)
            if "error" in msg:
                self.close()
                raise ModelServerError(str(msg["error"]))
            if msg.get("done"):
                self.stats = {k: msg.get(k) for k in ("eval_count", "eval_duration", "prompt_eval_count",
                                                      "prompt_eval_duration", "load_duration", "total_duration",
                                                      "done_reason")}
                self.close()
                raise StopIteration
            piece = (msg.get("message") or {}).get("content") or ""
            if piece:
                self.chunks += 1
                return piece

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._response.close()
            except Exception:
                pass


def tokens_per_second(stats: Dict[str, object]) -> Optional[float]:
    if stats.get("eval_count") and stats.get("eval_duration"):
        return float(stats["eval_count"]) / (float(stats["eval_duration"]) / 1e9)
    return None
