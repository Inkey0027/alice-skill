"""Автоматические тесты навыка (запуск: python3 -m unittest -v)."""
import unittest

import app as skill


def ask(client, phrase):
    body = {"request": {"command": phrase, "original_utterance": phrase,
                        "type": "SimpleUtterance"},
            "session": {"new": False}, "version": "1.0"}
    return client.post("/alice", json=body).get_json()


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.client = skill.app.test_client()

    def test_health(self):
        self.assertEqual(self.client.get("/health").status_code, 200)

    def test_intents(self):
        cases = {
            "сколько памяти": "Всего памяти",
            "сколько места на диске": "Объём диска",
            "какая нагрузка": "Средняя нагрузка",
            "сколько работает система": "работает",
            "помощь": "Я умею",
            "привет": "Здравствуйте",
            "покажи память": "Всего памяти",
            "сколько осталось места": "Объём диска",
        }
        for phrase, expected in cases.items():
            with self.subTest(phrase=phrase):
                r = ask(self.client, phrase)
                self.assertIn(expected, r["response"]["text"])
                self.assertFalse(r["response"]["end_session"])

    def test_unknown_and_exit(self):
        self.assertIn("Не поняла",
                      ask(self.client, "абракадабра")["response"]["text"])
        self.assertTrue(
            ask(self.client, "хватит")["response"]["end_session"])

    def test_ping_and_empty_body(self):
        self.assertEqual(ask(self.client, "ping")["response"]["text"], "Pong")
        r = self.client.post("/alice", data="не json").get_json()
        self.assertIn("response", r)

    def test_injection_is_not_executed(self):
        r = ask(self.client, "память; rm -rf /")
        self.assertIn("Всего памяти", r["response"]["text"])
        self.assertIsNone(skill.from_script("memory; id"))

    def test_fallback_without_script(self):
        old = skill.SCRIPT
        skill.SCRIPT = "/nonexistent/sysinfo.sh"
        try:
            r = ask(self.client, "сколько памяти")
            self.assertIn("Всего памяти", r["response"]["text"])
        finally:
            skill.SCRIPT = old

    def test_plural(self):
        self.assertEqual(skill.ru_plural(1, ("час", "часа", "часов")), "час")
        self.assertEqual(skill.ru_plural(3, ("час", "часа", "часов")), "часа")
        self.assertEqual(skill.ru_plural(11, ("час", "часа", "часов")), "часов")


if __name__ == "__main__":
    unittest.main()
