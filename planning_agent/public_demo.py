"""What changes when the app runs as a public demo, on Streamlit Community Cloud: the keys come from the app's
secrets, and a cap on questions and a single model keep a shared link from running up the model bill.

The limits are on unless DEMO_LIMITS is off. Put DEMO_LIMITS=off in .env to lift them on your own machine.
"""
import datetime as dt
import os
import threading

import streamlit as st
from streamlit.errors import StreamlitSecretNotFoundError

from planning_agent.agent import DEFAULT_MODEL, MODELS

QUESTIONS_PER_VISIT = 20  # two full tours of the agent (the six examples, a trap and a follow-up) without a reload
# for the whole app, so reloading the page (a new visit) can't get around the cap. Resets at midnight UTC
QUESTIONS_PER_DAY = 100
DEMO_PAGE = "https://github.com/Mobinzarreh/inventory-health-copilot/blob/main/docs/agent_demo.md"


def secret_values(secrets: dict) -> dict[str, str]:
    """The secrets as environment variables. TOML reads LANGSMITH_TRACING = true as a boolean, but LangSmith only
    switches on for the text "true", so booleans and numbers become text. Sections ([name] tables) are skipped."""
    values = {}
    for name, value in secrets.items():
        if isinstance(value, bool):
            values[name] = str(value).lower()
        elif isinstance(value, (str, int, float)):
            values[name] = str(value)
    return values


def load_secrets() -> None:
    """On Streamlit Cloud the keys sit in the app's secrets. Copy them to the environment, where the code reads them."""
    try:
        secrets = dict(st.secrets)
    except StreamlitSecretNotFoundError:  # running locally: the keys come from .env
        return
    for name, value in secret_values(secrets).items():
        os.environ.setdefault(name, value)


def limits_on() -> bool:
    """On unless DEMO_LIMITS says off, so a deploy that forgets the setting is still capped."""
    return os.environ.get("DEMO_LIMITS", "on").strip().lower() not in ("off", "false", "0")


def model_names() -> list[str]:
    """The models in the picker. The public demo offers only the default, the cheaper Claude model."""
    return list(MODELS) if not limits_on() else [DEFAULT_MODEL]


def limit_message(asked_this_visit: int, asked_today: int) -> str | None:
    """Why no more questions can be asked now, or None if one can."""
    if asked_this_visit >= QUESTIONS_PER_VISIT:
        return (f"That's the {QUESTIONS_PER_VISIT} questions this public demo answers per visit. More answers, with "
                f"screenshots, are on the [agent demo page]({DEMO_PAGE}), and the code on GitHub runs with your own "
                "key.")
    if asked_today >= QUESTIONS_PER_DAY:
        return (f"The demo has answered its {QUESTIONS_PER_DAY} questions for today and opens again tomorrow "
                f"(midnight UTC). Meanwhile, answers with screenshots are on the [agent demo page]({DEMO_PAGE}).")
    return None


@st.cache_resource
def daily_counter() -> dict:
    """Questions asked today across every visitor: one counter for the whole server."""
    return {"day": "", "count": 0, "lock": threading.Lock()}


def today() -> str:
    return dt.datetime.now(dt.UTC).date().isoformat()


def asked_today() -> int:
    counter = daily_counter()
    return counter["count"] if counter["day"] == today() else 0


def question_limit() -> str | None:
    """Why this visitor can't ask another question now, or None. Always None when the limits are off."""
    if not limits_on():
        return None
    return limit_message(st.session_state.get("questions_asked", 0), asked_today())


def count_question() -> None:
    """Count a question as it starts, failed or not: each one costs model calls either way."""
    st.session_state["questions_asked"] = st.session_state.get("questions_asked", 0) + 1
    counter = daily_counter()
    with counter["lock"]:
        if counter["day"] != today():
            counter.update(day=today(), count=0)
        counter["count"] += 1
