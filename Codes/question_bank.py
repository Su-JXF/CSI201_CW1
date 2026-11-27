"""Loading and validation of the question bank (server side only).

The format is the compulsory schema of the Coursework Specification. The
whole file is checked before the server opens its listening socket. Any
violation makes the complete file invalid.
"""

import json
import os
import string

MAX_FILE_SIZE = 1024 * 1024          # 1 MB
ID_CHARACTERS = set(string.ascii_letters + string.digits + "_-")
OPTION_KEYS = ("A", "B", "C", "D")


class QuestionBankError(Exception):
    """The question bank cannot be used. The text says where and why."""


def _fail(where, reason):
    raise QuestionBankError("%s: %s" % (where, reason))


def _check_text(value, where, minimum, maximum, visible=True):
    """A string whose length is in range; if `visible`, it must not be blank."""
    if not isinstance(value, str):
        _fail(where, "must be a string")
    if not minimum <= len(value) <= maximum:
        _fail(where, "must have %d to %d characters" % (minimum, maximum))
    if visible and minimum > 0 and value.strip() == "":
        _fail(where, "must contain at least one visible character")


def _check_id(value, where, used_ids):
    if not isinstance(value, str):
        _fail(where, "must be a string")
    if not 1 <= len(value) <= 32 or not set(value) <= ID_CHARACTERS:
        _fail(where, "must be 1 to 32 letters, digits, underscores or hyphens")
    if value in used_ids:
        _fail(where, "duplicate identifier '%s'" % value)
    used_ids.add(value)


def _check_int(value, where, minimum, maximum):
    # bool is a subclass of int in Python, but true/false is not a JSON integer.
    if type(value) is not int:
        _fail(where, "must be an integer")
    if not minimum <= value <= maximum:
        _fail(where, "must be from %d to %d" % (minimum, maximum))


def _check_question(question, where, question_ids):
    if not isinstance(question, dict):
        _fail(where, "must be an object")
    for field in ("question_id", "text", "options", "answer", "time_limit", "points"):
        if field not in question:
            _fail(where, "missing required member '%s'" % field)
    _check_id(question["question_id"], where + ".question_id", question_ids)
    _check_text(question["text"], where + ".text", 1, 500)
    options = question["options"]
    if not isinstance(options, dict):
        _fail(where + ".options", "must be an object")
    if sorted(options.keys()) != list(OPTION_KEYS):
        _fail(where + ".options", "must contain exactly the keys A, B, C and D")
    for key in OPTION_KEYS:
        _check_text(options[key], where + ".options." + key, 1, 200, visible=False)
    if question["answer"] not in OPTION_KEYS:
        _fail(where + ".answer", "must be exactly A, B, C or D")
    _check_int(question["time_limit"], where + ".time_limit", 5, 60)
    _check_int(question["points"], where + ".points", 1, 1000)


def validate_question_bank(bank):
    """Check the parsed JSON value. Return the list of quizzes."""
    if not isinstance(bank, dict):
        _fail("top level", "must be one JSON object")
    for field in ("schema_version", "quizzes"):
        if field not in bank:
            _fail("top level", "missing required member '%s'" % field)
    if type(bank["schema_version"]) is not int or bank["schema_version"] != 1:
        _fail("schema_version", "must be exactly the integer 1")
    quizzes = bank["quizzes"]
    if not isinstance(quizzes, list):
        _fail("quizzes", "must be an array")
    if not 1 <= len(quizzes) <= 20:
        _fail("quizzes", "must contain 1 to 20 quizzes")

    quiz_ids = set()
    question_ids = set()            # question_id is unique in the whole file
    for i, quiz in enumerate(quizzes):
        where = "quizzes[%d]" % i
        if not isinstance(quiz, dict):
            _fail(where, "must be an object")
        for field in ("quiz_id", "title", "description", "questions"):
            if field not in quiz:
                _fail(where, "missing required member '%s'" % field)
        _check_id(quiz["quiz_id"], where + ".quiz_id", quiz_ids)
        _check_text(quiz["title"], where + ".title", 1, 100)
        _check_text(quiz["description"], where + ".description", 0, 300)
        questions = quiz["questions"]
        if not isinstance(questions, list):
            _fail(where + ".questions", "must be an array")
        if not 5 <= len(questions) <= 50:
            _fail(where + ".questions", "must contain 5 to 50 questions")
        for j, question in enumerate(questions):
            _check_question(question, "%s.questions[%d]" % (where, j), question_ids)
    return quizzes


def load_question_bank(path):
    """Read and validate the file. Raise QuestionBankError if it is unusable."""
    try:
        size = os.path.getsize(path)
        if size == 0:
            _fail(path, "file is empty")
        if size > MAX_FILE_SIZE:
            _fail(path, "file is larger than 1 MB")
        with open(path, "rb") as file:
            raw = file.read()
    except OSError as error:
        _fail(path, "cannot read file (%s)" % error.strerror)
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        _fail(path, "file is not UTF-8 encoded")
    try:
        bank = json.loads(text)
    except ValueError as error:
        _fail(path, "file is not valid JSON (%s)" % error)
    except RecursionError:
        _fail(path, "file is nested too deeply")
    return validate_question_bank(bank)
