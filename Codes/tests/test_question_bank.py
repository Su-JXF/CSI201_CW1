"""Unit tests for question-bank validation (question_bank.py)."""

import copy
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from question_bank import QuestionBankError, load_question_bank, validate_question_bank


def make_question(number):
    return {
        "question_id": "Q%03d" % number,
        "text": "Question %d?" % number,
        "options": {"A": "a", "B": "b", "C": "c", "D": "d"},
        "answer": "A",
        "time_limit": 5,
        "points": 100,
    }


def make_bank():
    """The smallest valid bank: one quiz with five questions."""
    return {
        "schema_version": 1,
        "quizzes": [
            {
                "quiz_id": "quiz-1",
                "title": "Quiz one",
                "description": "",
                "questions": [make_question(i) for i in range(1, 6)],
            }
        ],
    }


class ValidBankTests(unittest.TestCase):
    def test_minimal_bank_is_valid(self):
        self.assertEqual(len(validate_question_bank(make_bank())), 1)

    def test_submitted_questions_json_is_valid(self):
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "questions.json")
        quizzes = load_question_bank(path)
        self.assertGreaterEqual(len(quizzes), 2)
        for quiz in quizzes:
            self.assertGreaterEqual(len(quiz["questions"]), 5)

    def test_additional_members_are_permitted(self):
        bank = make_bank()
        bank["author"] = "team"
        bank["quizzes"][0]["difficulty"] = "easy"
        bank["quizzes"][0]["questions"][0]["hint"] = "none"
        validate_question_bank(bank)

    def test_boundary_values(self):
        bank = make_bank()
        quiz = bank["quizzes"][0]
        quiz["quiz_id"] = "a" * 32
        quiz["title"] = "t" * 100
        quiz["description"] = "d" * 300
        quiz["questions"][0].update(text="x" * 500, time_limit=60, points=1000)
        quiz["questions"][1].update(time_limit=5, points=1)
        quiz["questions"][0]["options"]["A"] = "o" * 200
        quiz["questions"][1]["options"]["B"] = " "     # options are checked for length only
        validate_question_bank(bank)


class InvalidBankTests(unittest.TestCase):
    def assert_invalid(self, change):
        bank = make_bank()
        change(bank)
        with self.assertRaises(QuestionBankError):
            validate_question_bank(bank)

    def test_top_level(self):
        with self.assertRaises(QuestionBankError):
            validate_question_bank([make_bank()])
        self.assert_invalid(lambda b: b.pop("schema_version"))
        self.assert_invalid(lambda b: b.pop("quizzes"))
        for value in (2, 0, "1", 1.0, True, None):
            self.assert_invalid(lambda b, v=value: b.update(schema_version=v))
        self.assert_invalid(lambda b: b.update(quizzes={}))
        self.assert_invalid(lambda b: b.update(quizzes=[]))

    def test_too_many_quizzes(self):
        def change(bank):
            quiz = bank["quizzes"][0]
            bank["quizzes"] = []
            for i in range(21):
                clone = copy.deepcopy(quiz)
                clone["quiz_id"] = "quiz-%d" % i
                for j, question in enumerate(clone["questions"]):
                    question["question_id"] = "Q-%d-%d" % (i, j)
                bank["quizzes"].append(clone)
        self.assert_invalid(change)

    def test_quiz_fields(self):
        quiz = lambda b: b["quizzes"][0]
        for field in ("quiz_id", "title", "description", "questions"):
            self.assert_invalid(lambda b, f=field: quiz(b).pop(f))
        for value in ("", "a" * 33, "has space", "café", 5, None):
            self.assert_invalid(lambda b, v=value: quiz(b).update(quiz_id=v))
        for value in ("", "   ", "t" * 101, 5):
            self.assert_invalid(lambda b, v=value: quiz(b).update(title=v))
        for value in ("d" * 301, None, 5):
            self.assert_invalid(lambda b, v=value: quiz(b).update(description=v))
        self.assert_invalid(lambda b: quiz(b).update(questions="none"))
        self.assert_invalid(lambda b: quiz(b)["questions"].pop())                 # only 4
        self.assert_invalid(lambda b: quiz(b).update(
            questions=[make_question(i) for i in range(51)]))                     # 51

    def test_duplicate_identifiers(self):
        def duplicate_quiz(bank):
            clone = copy.deepcopy(bank["quizzes"][0])
            for j, question in enumerate(clone["questions"]):
                question["question_id"] = "OTHER%d" % j
            bank["quizzes"].append(clone)
        self.assert_invalid(duplicate_quiz)

        def duplicate_question_in_other_quiz(bank):
            clone = copy.deepcopy(bank["quizzes"][0])
            clone["quiz_id"] = "quiz-2"          # question ids are still the same
            bank["quizzes"].append(clone)
        self.assert_invalid(duplicate_question_in_other_quiz)

    def test_question_fields(self):
        question = lambda b: b["quizzes"][0]["questions"][2]
        for field in ("question_id", "text", "options", "answer", "time_limit", "points"):
            self.assert_invalid(lambda b, f=field: question(b).pop(f))
        self.assert_invalid(lambda b: question(b).update(question_id="bad id"))
        for value in ("", "   ", "x" * 501, 7):
            self.assert_invalid(lambda b, v=value: question(b).update(text=v))
        for value in ("E", "a", "", "AB", 1, None, ["A"]):
            self.assert_invalid(lambda b, v=value: question(b).update(answer=v))
        for value in (4, 61, "15", 15.0, True, None):
            self.assert_invalid(lambda b, v=value: question(b).update(time_limit=v))
        for value in (0, 1001, "100", 99.5, None):
            self.assert_invalid(lambda b, v=value: question(b).update(points=v))

    def test_options(self):
        options = lambda b: b["quizzes"][0]["questions"][0]["options"]
        self.assert_invalid(lambda b: options(b).pop("D"))                        # missing key
        self.assert_invalid(lambda b: options(b).update(E="extra"))               # extra key
        self.assert_invalid(lambda b: options(b).update(A=""))
        self.assert_invalid(lambda b: options(b).update(A="o" * 201))
        self.assert_invalid(lambda b: options(b).update(A=1))
        self.assert_invalid(lambda b: b["quizzes"][0]["questions"][0].update(options=["a", "b", "c", "d"]))


class FileTests(unittest.TestCase):
    def write(self, data):
        handle, path = tempfile.mkstemp(suffix=".json")
        with os.fdopen(handle, "wb") as file:
            file.write(data)
        self.addCleanup(os.remove, path)
        return path

    def test_valid_file(self):
        path = self.write(json.dumps(make_bank()).encode("utf-8"))
        self.assertEqual(len(load_question_bank(path)), 1)

    def test_missing_file(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(os.path.join(tempfile.gettempdir(), "no-such-file-csi201.json"))

    def test_empty_file(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(b""))

    def test_file_larger_than_1_mb(self):
        bank = make_bank()
        bank["padding"] = "x" * (1024 * 1024)
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(json.dumps(bank).encode("utf-8")))

    def test_malformed_json(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(b'{"schema_version": 1, "quizzes": ['))

    def test_deeply_nested_json_is_rejected_not_a_crash(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(b"[" * 100000 + b"]" * 100000))
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(b'{"a":' * 50000 + b"1" + b"}" * 50000))

    def test_directory_instead_of_file(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(tempfile.gettempdir())

    def test_not_utf8(self):
        with self.assertRaises(QuestionBankError):
            load_question_bank(self.write(json.dumps(make_bank()).encode("utf-16")))


if __name__ == "__main__":
    unittest.main()
