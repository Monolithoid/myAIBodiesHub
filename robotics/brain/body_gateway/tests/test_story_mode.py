"""Tests of story_mode (messages while a story is read), without ROS.

    cd robotics/brain/body_gateway && python3 -m unittest discover -s tests -v
"""

import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

import story_mode  # noqa: E402

VIEW = {"title": "Voyage", "author": "Jules Verne", "year": 1864, "chapter": 2, "chapters": 45}


class TestView(unittest.TestCase):

    def test_only_a_story_activity(self):
        state = {"activity": {"game": "story", "view": VIEW}}
        self.assertEqual(story_mode.view_of(state), VIEW)
        for other in (None, {}, {"activity": None}, {"activity": {"game": "hangman"}}):
            self.assertIsNone(story_mode.view_of(other))

    def test_prompt_names_the_book_and_the_chapter(self):
        prompt = story_mode.system_prompt("Tu es NAO.", VIEW)
        for part in ("Tu es NAO.", "« Voyage », de Jules Verne", "chapitre 2 sur 45",
                     '{"kind": "book_question|greeting|off_topic"'):
            self.assertIn(part, prompt)
        self.assertNotIn("1864", prompt)


class TestAnswer(unittest.TestCase):

    def test_kind_and_speech(self):
        self.assertEqual(story_mode.answer_of({"kind": "greeting", "speech": " Salut\n toi "}),
                         {"kind": "greeting", "speech": "Salut toi"})
        long = story_mode.answer_of({"kind": "off_topic", "speech": "chut " * 200})
        self.assertLessEqual(len(long["speech"]), story_mode.SPEECH_MAX_CHARS + 1)

    def test_unusable(self):
        for bad in (None, [], {}, {"actions": []}, {"kind": "order", "speech": "a"},
                    {"kind": "greeting", "speech": "  "}, {"kind": "greeting", "speech": 3}):
            self.assertIsNone(story_mode.answer_of(bad))


class TestDesk(unittest.TestCase):

    def setUp(self):
        self.time = 1000.0
        self.given_up = []
        self.desk = story_mode.StoryDesk(self.given_up.append, now=lambda: self.time)

    def test_one_message_at_a_time_then_the_delay(self):
        self.assertEqual(self.desk.open(), "")
        self.assertEqual(self.desk.open(), "story_busy")
        self.assertFalse(self.desk.waiting())
        self.desk.ready({"n": 1})
        self.assertEqual(self.desk.open(), "story_busy")
        self.time += 20
        self.assertEqual(self.desk.take(), {"n": 1})
        self.assertIsNone(self.desk.take())
        self.time += 119
        self.assertEqual(self.desk.open(), "story_delay")      # counted from the answer said
        self.time += 1
        self.assertEqual(self.desk.open(), "")

    def test_a_failure_starts_no_delay(self):
        self.desk.open()
        self.desk.failed()
        self.assertEqual(self.desk.open(), "")

    def test_delay_set_by_the_reader(self):
        self.desk.set_delay(10)
        for bad in (None, -1, 4000, "5", True):
            self.desk.set_delay(bad)
        self.assertEqual(self.desk.delay_s, 10)
        self.desk.open()
        self.desk.ready({})
        self.desk.take()
        self.time += 10
        self.assertEqual(self.desk.open(), "")

    def test_dropped_at_the_end_of_the_reading(self):
        self.desk.drop()
        self.desk.open()
        self.desk.ready({"n": 1})
        self.desk.drop()
        self.assertEqual(self.given_up, [{"n": 1}])
        self.assertIsNone(self.desk.take())
        self.assertEqual(self.desk.open(), "")

    def test_an_answer_never_asked_for_is_given_up(self):
        self.desk.open()
        self.desk.ready({"n": 1})
        self.time += story_mode.PENDING_MAX_S + 1
        self.assertFalse(self.desk.waiting())
        self.assertEqual(self.given_up, [{"n": 1}])
        self.assertIsNone(self.desk.take())
        self.assertEqual(self.desk.open(), "")


if __name__ == "__main__":
    unittest.main()
