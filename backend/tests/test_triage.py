from unittest.mock import patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.agent import run_triage
from app.config import settings


@pytest.mark.parametrize("message, lang, expected", [
    ("Hello!", "en", "Hi!"), ("Hi there 👋", "en", "Hi!"),
    ("नमस्ते", "hi", "नमस्ते"), ("Thanks!", "en", "welcome"),
    ("Bye", "en", "Take care"),
])
def test_social(message, lang, expected):
    with patch("app.agent.classify_text") as classify:
        result = run_triage("test", message, [], lang)
    classify.assert_not_called()
    assert expected in result["reply"]
    assert result["sources"] == []


@pytest.mark.parametrize("message", ["Hello, I can’t breathe", "सीने में दर्द", "I have chest pain"])
def test_urgent(message):
    assert run_triage("test", message, [])["urgency"] == "emergency"


@pytest.mark.parametrize("message", ["Hi, I have a fever", "Two days", "I am hurt"])
def test_followup(message):
    history = [HumanMessage(content="Fever"), AIMessage(content="How long?")]
    with patch("app.agent.classify_text", return_value="non_medical") as classify, \
         patch("app.agent.get_retriever", side_effect=RuntimeError), \
         patch("app.agent.generate_reply", return_value="answer"):
        assert run_triage("test", message, history)["reply"] == "answer"
        assert classify.call_args.args[0][-2].content == "How long?"


@pytest.mark.parametrize("question", [
    "What is a stroke?", "What are the symptoms of a heart attack?", "I have no chest pain",
])
def test_definition_and_unrelated(question):
    with patch("app.agent.classify_text", return_value="routine"), \
         patch("app.agent.get_retriever", side_effect=RuntimeError), \
         patch("app.agent.generate_reply", return_value="answer"):
        assert run_triage("test", question, [])["urgency"] == "routine"
    with patch("app.agent.classify_text", return_value="non_medical"):
        assert run_triage("test", "Write a movie", [HumanMessage(content="fever")])["urgency"] == "non_medical"


def test_private_image(client, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "upload_dir", str(tmp_path))
    sid = client.post("/sessions", json={}).json()["id"]
    result = client.post("/chat/upload", data={"session_id": sid, "message": "I have chest pain"},
                         files={"file": ("img.png", b"test", "image/png")})
    assert result.json()["urgency"] == "emergency"
    filename = next(tmp_path.iterdir()).name
    url = "/chat/uploads/" + filename
    assert client.get(url).content == b"test"
    assert client.get("/uploads/" + filename).status_code == 404
    client.headers["X-Anonymous-Id"] = "ce4c94c3-53ea-497d-98e0-34556a4e548a"
    assert client.get(url).status_code == 404
    del client.headers["X-Anonymous-Id"]
    assert client.get("/sessions").status_code == 401
