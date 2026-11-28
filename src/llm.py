"""Single place that talks to Groq, with sensible fallbacks."""

from groq import Groq

from src.config import get_model_names, get_secret


class LLMUnavailable(RuntimeError):
    """Raised when no language model could produce an answer."""


def get_groq_client():
    api_key = get_secret("GROQ_API_KEY")

    if not api_key:
        raise LLMUnavailable(
            "GROQ_API_KEY is missing. Add it to your .env file locally "
            "or to Streamlit Secrets when deployed."
        )

    return Groq(api_key=api_key)


def chat_completion(
    messages,
    temperature=0.4,
    max_tokens=1500,
    json_mode=False
):
    """Return the assistant text. Tries each configured model in turn.

    Reasoning models spend part of max_tokens on hidden reasoning, so the
    default budget is generous and reasoning effort is kept low.
    """

    client = get_groq_client()
    last_error = None

    for model in get_model_names():

        attempts = [
            {"reasoning_effort": "low"} if "gpt-oss" in model else {},
            {}
        ]

        if json_mode:
            attempts = [
                {**extra, "response_format": {"type": "json_object"}}
                for extra in attempts
            ] + attempts

        for extra in attempts:

            try:

                response = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    temperature=temperature,
                    max_completion_tokens=max_tokens,
                    **extra
                )

                text = (response.choices[0].message.content or "").strip()

                if text:
                    return text

            except Exception as error:
                last_error = error

    raise LLMUnavailable(
        f"The AI service did not respond ({last_error}). "
        "Please check the API key and try again."
    )
