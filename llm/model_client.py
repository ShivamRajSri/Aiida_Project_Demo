from typing import Iterator

import httpx
import ollama

from config import settings


class LLMUnavailable(RuntimeError):
    """The model cannot answer right now; the message is safe to show to the user."""


class ModelClient:
    def __init__(self, model: str = settings.LLM_MODEL):
        self.model = model
        self._num_gpu = None if settings.LLM_NUM_GPU is None else int(settings.LLM_NUM_GPU)
        self._client = ollama.Client(host=settings.OLLAMA_HOST, timeout=settings.LLM_TIMEOUT)
        self._probe = ollama.Client(host=settings.OLLAMA_HOST, timeout=3)

    def status(self) -> dict:
        """Report whether Ollama is reachable and the model is pulled."""
        try:
            names = [m.model or "" for m in self._probe.list().models]
        except Exception:
            return {"available": False, "model": self.model,
                    "detail": "Ollama is not running. Start it with `ollama serve`."}
        if not any(n == self.model or n.split(":")[0] == self.model for n in names):
            return {"available": False, "model": self.model,
                    "detail": f"Model not found. Run `ollama pull {self.model}`."}
        return {"available": True, "model": self.model, "detail": ""}

    def stream(self, system_prompt: str, user_message: str,
               history: list[dict] | None = None, max_tokens: int = 700) -> Iterator[str]:
        options = {"temperature": 0, "num_ctx": settings.LLM_CONTEXT, "num_predict": max_tokens}
        messages = [
            {"role": "system", "content": system_prompt},
            *(history or []),
            {"role": "user", "content": user_message},
        ]
        while True:
            if self._num_gpu is not None:
                options["num_gpu"] = self._num_gpu
            started = False
            try:
                for part in self._client.chat(model=self.model, messages=messages,
                                              options=options, stream=True):
                    if part.message.content:
                        started = True
                        yield part.message.content
                return
            except (ollama.ResponseError, httpx.HTTPError, ConnectionError) as exc:
                if "CUDA" in str(exc) and self._num_gpu != 0 and not started:
                    self._num_gpu = 0    # the GPU is unusable: stay on the CPU from now on
                    continue
                raise LLMUnavailable(self._explain(exc)) from exc

    def chat(self, system_prompt: str, user_message: str,
             history: list[dict] | None = None, max_tokens: int = 700) -> str:
        return "".join(self.stream(system_prompt, user_message, history, max_tokens))

    def _explain(self, exc: Exception) -> str:
        text = str(exc)
        if isinstance(exc, httpx.TimeoutException):
            return "The model took too long to answer."
        if "CUDA" in text:
            return "The model crashed on the GPU."
        if "memory" in text.lower():
            return "There is not enough free memory to load the model."
        if isinstance(exc, ollama.ResponseError):
            return f"Ollama returned an error: {text.splitlines()[0][:200]}"
        return "Ollama is not running. Start it with `ollama serve`."
