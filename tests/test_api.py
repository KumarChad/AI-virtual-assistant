import os
import unittest
from pathlib import Path

from fastapi.testclient import TestClient


TEST_DB_PATH = Path("test_assistant.db")
os.environ["DATABASE_URL"] = "sqlite:///./test_assistant.db"
os.environ["ENABLE_WIKIPEDIA_LOOKUPS"] = "0"

import main  # noqa: E402
from database import Base, engine  # noqa: E402


class ApiTests(unittest.TestCase):
    def setUp(self):
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)
        self.client = TestClient(main.app)

    def tearDown(self):
        self.client.close()
        Base.metadata.drop_all(bind=engine)

    @classmethod
    def tearDownClass(cls):
        engine.dispose()
        if TEST_DB_PATH.exists():
            TEST_DB_PATH.unlink()

    def signup_and_login(self):
        signup_response = self.client.post(
            "/signup",
            json={"name": "alice", "email": "alice@example.com", "password": "secret123"},
        )
        self.assertEqual(signup_response.status_code, 200)

        login_response = self.client.post("/login", json={"name": "alice", "password": "secret123"})
        self.assertEqual(login_response.status_code, 200)
        self.assertEqual(login_response.json()["message"], "success")

    def test_signup_login_and_protected_route(self):
        self.signup_and_login()

        protected_response = self.client.get("/protected")
        self.assertEqual(protected_response.status_code, 200)
        self.assertEqual(protected_response.json()["message"], "hello, alice")

    def test_create_list_and_delete_alarm(self):
        self.signup_and_login()

        create_response = self.client.post("/alarms/", json={"time": "07:30", "label": "Workout"})
        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(create_response.json()["alarm"]["time"], "07:30")

        list_response = self.client.get("/alarms/")
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["alarms"]), 1)

        alarm_id = list_response.json()["alarms"][0]["id"]
        delete_response = self.client.delete(f"/alarms/{alarm_id}")
        self.assertEqual(delete_response.status_code, 200)

        final_list_response = self.client.get("/alarms/")
        self.assertEqual(final_list_response.status_code, 200)
        self.assertEqual(final_list_response.json()["alarms"], [])

    def test_create_list_update_and_delete_calendar_event(self):
        self.signup_and_login()

        create_response = self.client.post(
            "/calendar/events/",
            json={
                "event_date": "2026-06-15",
                "event_time": "09:30",
                "title": "Dentist appointment",
                "details": "Bring reports",
            },
        )
        self.assertEqual(create_response.status_code, 200)
        self.assertEqual(create_response.json()["event"]["title"], "Dentist appointment")

        list_response = self.client.get("/calendar/events/")
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["events"]), 1)

        event_id = list_response.json()["events"][0]["id"]
        update_response = self.client.put(
            f"/calendar/events/{event_id}",
            json={
                "event_date": "2026-06-15",
                "event_time": "10:00",
                "title": "Dentist appointment updated",
                "details": "Bring x-rays",
            },
        )
        self.assertEqual(update_response.status_code, 200)
        self.assertEqual(update_response.json()["event"]["event_time"], "10:00")

        delete_response = self.client.delete(f"/calendar/events/{event_id}")
        self.assertEqual(delete_response.status_code, 200)

        final_list_response = self.client.get("/calendar/events/")
        self.assertEqual(final_list_response.status_code, 200)
        self.assertEqual(final_list_response.json()["events"], [])

    def test_qa_route_can_create_alarm_command(self):
        self.signup_and_login()

        qa_response = self.client.post(
            "/qa/",
            json={"question": "set alarm for 8:15 pm called Study session"},
        )
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("20:15", qa_response.json()["answer"])

        list_response = self.client.get("/alarms/")
        self.assertEqual(len(list_response.json()["alarms"]), 1)
        self.assertEqual(list_response.json()["alarms"][0]["label"], "Study session")

    def test_qa_route_supports_natural_alarm_phrasing(self):
        self.signup_and_login()

        qa_response = self.client.post(
            "/qa/",
            json={"question": "can you set up an alarm for 6:45 am called Wake up"},
        )
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("06:45", qa_response.json()["answer"])

        list_response = self.client.get("/alarms/")
        self.assertEqual(len(list_response.json()["alarms"]), 1)
        self.assertEqual(list_response.json()["alarms"][0]["label"], "Wake up")

    def test_qa_route_can_create_calendar_event_command(self):
        self.signup_and_login()

        qa_response = self.client.post(
            "/qa/",
            json={"question": "add calendar event on 2026-06-20 at 2:45 pm called Project sync"},
        )
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("2026-06-20", qa_response.json()["answer"])
        self.assertIn("14:45", qa_response.json()["answer"])

        list_response = self.client.get("/calendar/events/")
        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.json()["events"]), 1)
        self.assertEqual(list_response.json()["events"][0]["title"], "Project sync")

    def test_chat_history_tracks_messages(self):
        self.signup_and_login()

        qa_response = self.client.post("/qa/", json={"question": "hello"})
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("assistant_message", qa_response.json())

        history_response = self.client.get("/chat/history")
        self.assertEqual(history_response.status_code, 200)
        history = history_response.json()["messages"]
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["role"], "assistant")

    def test_chat_history_can_be_cleared(self):
        self.signup_and_login()
        self.client.post("/qa/", json={"question": "hello"})

        clear_response = self.client.delete("/chat/history")
        self.assertEqual(clear_response.status_code, 200)

        history_response = self.client.get("/chat/history")
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(history_response.json()["messages"], [])

    def test_qa_route_answers_math_question(self):
        self.signup_and_login()

        qa_response = self.client.post("/qa/", json={"question": "what is 12 * 3"})
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("36", qa_response.json()["answer"])

    def test_qa_route_rejects_oversized_math_expression(self):
        # Chained exponentiation (9**9**9 == 9**(9**9)) is cheap to type but
        # explosive to evaluate; this must return quickly with a graceful
        # message instead of hanging the worker thread.
        self.signup_and_login()

        qa_response = self.client.post("/qa/", json={"question": "what is 9**9**9"})
        self.assertEqual(qa_response.status_code, 200)
        self.assertIn("too large", qa_response.json()["answer"])

    def test_generate_route_returns_lightweight_response(self):
        response = self.client.post("/generate/", json={"prompt": "hello"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("I am here", response.json()["response"])
        self.assertEqual(response.json()["mode"], "local")

    def test_transcribe_route_requires_file(self):
        response = self.client.post("/transcribe/")
        self.assertEqual(response.status_code, 422)


class LocalModelSupportTests(unittest.TestCase):
    """build_openai_client_kwargs is a pure function, so it can be tested
    directly without needing to reimport main with different env vars."""

    def test_cloud_openai_uses_real_key_and_default_base_url(self):
        kwargs = main.build_openai_client_kwargs("sk-real-key", None, 20.0)
        self.assertEqual(kwargs["api_key"], "sk-real-key")
        self.assertNotIn("base_url", kwargs)

    def test_local_model_server_uses_placeholder_key_and_custom_base_url(self):
        kwargs = main.build_openai_client_kwargs(None, "http://localhost:11434/v1", 20.0)
        self.assertEqual(kwargs["base_url"], "http://localhost:11434/v1")
        self.assertEqual(kwargs["api_key"], main.LOCAL_MODEL_PLACEHOLDER_API_KEY)

    def test_explicit_key_is_kept_even_with_a_local_base_url(self):
        # Some local servers (e.g. behind an auth proxy) do check the key.
        kwargs = main.build_openai_client_kwargs("some-key", "http://localhost:8080/v1", 20.0)
        self.assertEqual(kwargs["api_key"], "some-key")
        self.assertEqual(kwargs["base_url"], "http://localhost:8080/v1")


if __name__ == "__main__":
    unittest.main()
