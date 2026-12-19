import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from actions import execute
from assistant import answer, document_text
from memory import Memory


class MemoryTests(unittest.TestCase):
    def test_settings_history_and_due_tasks(self):
        with tempfile.TemporaryDirectory() as root:
            db = Memory(root)
            db.save("theme", "Light")
            self.assertEqual(db.setting("theme"), "Light")
            db.remember("hello", "hi")
            self.assertEqual(db.recent(), [("hello", "hi")])
            self.assertEqual(db.history("ell")[0][1:], ("hello", "hi"))
            db.run("INSERT INTO tasks(title, due) VALUES(?, ?)", ("Review", "2025-01-01T09:00"))
            self.assertEqual(db.due("2025-01-01T10:00"), [(1, "Review")])


class ActionTests(unittest.TestCase):
    def test_files_are_confined_to_jarvis_storage(self):
        with tempfile.TemporaryDirectory() as root:
            db = Memory(root)
            self.assertIn("Created plan.txt", execute(("desktop_action", {"action": "file", "value": "plan.txt"}), db, lambda _: True))
            self.assertEqual(execute(("desktop_action", {"action": "find", "value": "plan"}), db, lambda _: True), "plan.txt")
            with self.assertRaisesRegex(ValueError, "simple name"):
                execute(("desktop_action", {"action": "file", "value": "../outside.txt"}), db, lambda _: True)
            self.assertFalse((Path(root).parent / "outside.txt").exists())


class AssistantTests(unittest.TestCase):
    def test_local_routing_and_missing_key_message(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, {"GEMINI_API_KEY": ""}, clear=False):
            db = Memory(root)
            self.assertEqual(answer(db, "time", lambda _: True).startswith("It is "), True)
            self.assertIn("Added task", answer(db, "task revise algorithms", lambda _: True))
            self.assertIn("GEMINI_API_KEY is not set", answer(db, "Explain Dijkstra", lambda _: True))

    def test_utf8_documents_only(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "notes.txt"
            path.write_text("Breadth-first search visits a graph level by level.", encoding="utf-8")
            self.assertIn("level by level", document_text(path))
            bad = Path(root) / "notes.md"
            bad.write_text("unsupported", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "PDF"):
                document_text(bad)
