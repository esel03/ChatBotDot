import tempfile
import unittest
from pathlib import Path

from .contracts import Answer, Decision, Profile, Source
from .service import Assistant, EmptyTranscript
from .store import Store


class Model:
    def __init__(self):
        self.action = "search"

    def run(self, schema, instruction, data):
        if schema is Decision:
            return Decision(action=self.action, query="Баухаус", event="Музей", event_date="в субботу", related_event_ids=[])
        if schema is Profile:
            return Profile(role=data["description"], style="кратко", priorities=[])
        return Answer(text="Готово.")


class Search:
    count = 0

    def search(self, query):
        self.count += 1
        return [Source(title=query, url="https://ru.wikipedia.org/wiki/Баухаус", excerpt="Школа архитектуры")]


class Voice:
    def transcribe(self, audio, language):
        return audio.decode()

    def synthesize(self, text):
        return text.encode()


class AssistantTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.database = Path(directory.name) / "voice.sqlite3"
        self.model = Model()
        self.search = Search()
        self.bot = Assistant(Store(self.database), self.model, self.search, Voice(), Voice())

    def test_audio_search_summary_and_retry(self):
        first = self.bot.turn("search", "", "Найди Баухаус".encode())
        self.assertEqual(len(first.sources), 1)
        self.assertEqual(self.bot.turn("search", "", b"duplicate"), first)
        self.model.action = "summarize"
        summary = self.bot.turn("summary", "Сделай сводку", None)
        self.assertEqual(summary.sources, first.sources)
        self.assertEqual(self.search.count, 1)
        self.assertEqual(self.bot.audio(summary), "Готово.".encode())

    def test_event_and_role_are_persisted(self):
        self.bot.compile_profile("Помощник по архитектуре")
        self.model.action = "save_event"
        self.bot.turn("event", "Запомни: в субботу музей", None)
        store = Store(self.database)
        self.assertEqual(store.profile().role, "Помощник по архитектуре")
        self.assertEqual(store.events()[0]["event_date"], "в субботу")
        self.assertEqual(len(store.turns()), 1)

    def test_empty_recording_does_not_create_history(self):
        with self.assertRaises(EmptyTranscript):
            self.bot.turn("empty", "", b" ")
        self.assertEqual(self.bot.store.turns(), [])
