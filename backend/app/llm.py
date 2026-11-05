import time
from openai import OpenAI, RateLimitError, APIStatusError
from langchain_core.messages import BaseMessage
from langsmith import traceable

from app.config import settings
from app.logging_config import get_logger

logger = get_logger("empathixai.llm")

_client = None

# GPT OSS models are reasoning models. Low effort keeps them fast and leaves
# most of the token budget for the actual answer.
LOW_REASONING = {"reasoning_effort": "low", "include_reasoning": False}


def get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(
            api_key=settings.groq_api_key,
            base_url=settings.groq_base_url,
        )
    return _client


def _to_openai_messages(lc_messages: list[BaseMessage]) -> list[dict]:
    role_map = {"system": "system", "human": "user", "ai": "assistant"}
    return [
        {"role": role_map.get(m.type, "user"), "content": m.content}
        for m in lc_messages
    ]


def _call_with_retry(
    model: str,
    messages: list[dict],
    max_completion_tokens: int,
    temperature: float = 0.4,
    extra_body: dict | None = None,
    max_attempts: int = 3,
) -> str:
    client = get_client()
    last_error = None
    for attempt in range(1, max_attempts + 1):
        try:
            start = time.perf_counter()
            response = client.chat.completions.create(
                model=model,
                messages=messages,
                max_completion_tokens=max_completion_tokens,
                temperature=temperature,
                extra_body=extra_body or {},
            )
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            choice = response.choices[0]
            content = (choice.message.content or "").strip()
            if not content and choice.finish_reason == "length":
                logger.warning(
                    "llm_empty_reply_token_limit",
                    extra={"model": model, "max_completion_tokens": max_completion_tokens},
                )
            logger.info(
                "llm_call_succeeded",
                extra={"model": model, "attempt": attempt, "duration_ms": duration_ms},
            )
            return content
        except RateLimitError as e:
            last_error = e
            if attempt < max_attempts:
                logger.warning("llm_call_retrying", extra={"attempt": attempt, "reason": "rate_limited"})
                time.sleep(attempt * 3)
                continue
            logger.error("llm_call_failed", extra={"attempt": attempt, "error": str(e)})
            raise
        except APIStatusError as e:
            last_error = e
            if e.status_code >= 500 and attempt < max_attempts:
                logger.warning("llm_call_retrying", extra={"attempt": attempt, "reason": f"server_{e.status_code}"})
                time.sleep(attempt * 3)
                continue
            logger.error("llm_call_failed", extra={"attempt": attempt, "error": str(e)})
            raise
    raise last_error


@traceable(name="generate_text_reply", run_type="llm")
def generate_reply(lc_messages: list[BaseMessage], max_tokens: int = 1024) -> str:
    return _call_with_retry(
        settings.text_model,
        _to_openai_messages(lc_messages),
        max_completion_tokens=max_tokens,
        extra_body=LOW_REASONING,
    )


@traceable(name="classify_text", run_type="llm")
def classify_text(lc_messages: list[BaseMessage]) -> str:
    return _call_with_retry(
        settings.classifier_model,
        _to_openai_messages(lc_messages),
        max_completion_tokens=300,
        temperature=0.0,
        extra_body=LOW_REASONING,
    )


@traceable(name="generate_vision_reply", run_type="llm")
def generate_vision_reply(system_prompt: str, user_text: str, image_data_url: str) -> str:
    if not settings.vision_model:
        raise RuntimeError("VISION_MODEL is not set. Copy the vision model ID from the Groq console into your environment variables.")
    messages = [
        {"role": "system", "content": system_prompt},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": user_text or "Please analyze this image."},
                {"type": "image_url", "image_url": {"url": image_data_url}},
            ],
        },
    ]
    return _call_with_retry(settings.vision_model, messages, max_completion_tokens=1024)
