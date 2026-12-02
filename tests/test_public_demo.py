"""The limits that make the app safe to share by link: the SQL guards, the secrets and the question cap."""
from pathlib import Path

import pytest
import streamlit.logger
from streamlit.testing.v1 import AppTest

from planning_agent import database, tools
from planning_agent.agent import DEFAULT_MODEL, MODELS
from planning_agent.database import build_database
from planning_agent.public_demo import (QUESTIONS_PER_DAY, QUESTIONS_PER_VISIT, limit_message, limits_on,
                                        model_names, secret_values)
from planning_agent.tools import read_query

ROOT = Path(__file__).resolve().parent.parent
RUNAWAY = "SELECT COUNT(*) FROM daily_stock a, daily_stock b"  # a join on nothing: about a billion row pairs

streamlit.logger.set_log_level("error")  # the dashboard's cache warns when it runs outside the app, harmlessly


@pytest.fixture(scope="module")
def engine():
    return build_database()


def test_a_normal_query_still_works(engine):
    rows = read_query("SELECT location, COUNT(*) AS pairs FROM inventory_health GROUP BY location", engine)
    assert len(rows) == 4


def test_a_runaway_query_is_stopped_and_the_database_keeps_working(engine, monkeypatch):
    monkeypatch.setattr(database, "QUERY_SECONDS", 0.2)
    with pytest.raises(ValueError, match="was stopped"):
        read_query(RUNAWAY, engine)
    assert len(read_query("SELECT part_number FROM parts", engine)) > 0


def test_a_huge_result_is_refused(engine, monkeypatch):
    monkeypatch.setattr(tools, "QUERY_ROWS", 100)
    assert len(read_query("SELECT * FROM daily_stock LIMIT 100", engine)) == 100
    with pytest.raises(ValueError, match="over 100 rows"):
        read_query("SELECT * FROM daily_stock LIMIT 101", engine)


def test_writes_are_still_refused(engine):
    with pytest.raises(ValueError, match="only one SELECT"):
        read_query("DELETE FROM flags", engine)


def test_secrets_become_text():
    secrets = {"KEY": "abc", "LANGSMITH_TRACING": True, "OFF": False, "PORT": 8501, "section": {"a": "b"}}
    assert secret_values(secrets) == {"KEY": "abc", "LANGSMITH_TRACING": "true", "OFF": "false", "PORT": "8501"}


@pytest.mark.parametrize("value, on", [(None, True), ("on", True), ("off", False), ("FALSE", False), ("0", False)])
def test_limits_are_on_unless_switched_off(monkeypatch, value, on):
    if value is None:
        monkeypatch.delenv("DEMO_LIMITS", raising=False)
    else:
        monkeypatch.setenv("DEMO_LIMITS", value)
    assert limits_on() is on
    assert model_names() == ([DEFAULT_MODEL] if on else list(MODELS))


def test_question_cap():
    assert limit_message(QUESTIONS_PER_VISIT - 1, QUESTIONS_PER_DAY - 1) is None
    assert "per visit" in limit_message(QUESTIONS_PER_VISIT, 0)
    assert "for today" in limit_message(0, QUESTIONS_PER_DAY)


def test_the_chat_page_stops_at_the_cap(monkeypatch):
    monkeypatch.setenv("ASU_CREATEAI_API_KEY", "not-used")  # no question is asked, so the model is never called
    monkeypatch.setenv("DEMO_LIMITS", "on")
    page = AppTest.from_file(str(ROOT / "planning_agent" / "chat_page.py"), default_timeout=60)
    page.session_state["questions_asked"] = QUESTIONS_PER_VISIT
    page.run()
    assert not page.exception
    assert "per visit" in page.info[0].value
    assert page.chat_input[0].disabled
    assert page.selectbox(key="model").disabled
