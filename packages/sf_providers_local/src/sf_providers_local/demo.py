"""Prepared answers for one full happy run: a small Python library that counts words."""

_INIT = '''"""Count words in text."""

from word_count.counter import count_words, top_words

__all__ = ["count_words", "top_words"]
'''

_COUNTER = r'''"""Word counting with the standard library only."""

import re
from collections import Counter

_WORD = re.compile(r"[^\W_]+(?:'[^\W_]+)*")


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def count_words(text: str) -> int:
    """How many words the text has."""
    return len(_words(text))


def top_words(text: str, limit: int = 10) -> list[tuple[str, int]]:
    """The most common words. Words with the same count are in alphabetical order."""
    counts = Counter(_words(text))
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))[:limit]
'''

_TESTS = """from word_count import count_words, top_words


def test_S_1_AC_1_counts_words_and_ignores_punctuation():
    assert count_words("Hello, world! It's me.") == 4


def test_S_1_AC_2_empty_text_has_no_words():
    assert count_words("") == 0


def test_S_2_AC_1_most_common_word_comes_first():
    assert top_words("the cat saw The dog and the cat", limit=2) == [("the", 3), ("cat", 2)]


def test_S_2_AC_2_ties_are_alphabetical():
    assert top_words("pear apple") == [("apple", 1), ("pear", 1)]
"""


def _envelope(
    artifact: dict[str, object], choices: list[dict[str, object]] | None = None
) -> dict[str, object]:
    return {"artifact": artifact, "choices": choices or [], "question": None}


def _review() -> dict[str, object]:
    return {"score": 0.93, "findings": []}


def _criterion(criterion_id: str, given: str, when: str, then: str) -> dict[str, str]:
    return {"id": criterion_id, "given": given, "when": when, "then": then}


def demo_answers() -> dict[str, dict[str, object]]:
    """One answer per model task, ready for FakeModel."""
    return {
        "define.brief": _envelope(
            {
                "type": "intake.brief",
                "schema_version": 1,
                "problem": "Writers count words by hand, which is slow and error-prone.",
                "goals": ["Count the words in a text", "Show the most common words"],
                "non_goals": ["A user interface", "Reading files"],
                "users": ["Python developers"],
                "project_type": "library",
                "open_questions": [],
            }
        ),
        "define.requirements": _envelope(
            {
                "type": "requirements.prd",
                "schema_version": 1,
                "summary": "A small Python library that counts words in text.",
                "stories": [
                    {
                        "id": "S-1",
                        "as_a": "Python developer",
                        "i_want": "to count the words in a text",
                        "so_that": "I can check its length",
                        "priority": "must",
                        "acceptance_criteria": [
                            _criterion(
                                "S-1.AC-1",
                                "a text with punctuation",
                                "I count its words",
                                "I get the number of words without the punctuation",
                            ),
                            _criterion("S-1.AC-2", "an empty text", "I count its words", "I get 0"),
                        ],
                    },
                    {
                        "id": "S-2",
                        "as_a": "Python developer",
                        "i_want": "to list the most common words",
                        "so_that": "I can spot repetition",
                        "priority": "must",
                        "acceptance_criteria": [
                            _criterion(
                                "S-2.AC-1",
                                "a text that repeats words in upper and lower case",
                                "I ask for the top words",
                                "I get the most common first, ignoring case",
                            ),
                            _criterion(
                                "S-2.AC-2",
                                "words with the same count",
                                "I ask for the top words",
                                "they are in alphabetical order",
                            ),
                        ],
                    },
                ],
                "non_functional": [
                    {
                        "category": "security",
                        "requirement": "No third-party packages at run time",
                        "measure": "The library imports only the standard library",
                    }
                ],
                "out_of_scope": ["Command line tool"],
                "assumptions": ["Texts fit in memory"],
            }
        ),
        "design.architecture": _envelope(
            {
                "type": "design.architecture",
                "schema_version": 1,
                "context": "One Python package with pure functions. It stores nothing.",
                "components": [
                    {
                        "id": "c-1",
                        "name": "counter",
                        "responsibility": "Split text into words, count and rank them",
                        "technology": "Python standard library",
                    }
                ],
                "story_coverage": [
                    {"story": "S-1", "components": ["c-1"]},
                    {"story": "S-2", "components": ["c-1"]},
                ],
                "risks": [
                    {
                        "risk": "People disagree on what a word is",
                        "mitigation": "The rule is one pattern, covered by tests",
                    }
                ],
                "monthly_cost_usd": 0,
            }
        ),
        "design.plan": _envelope(
            {
                "type": "plan.tasks",
                "schema_version": 1,
                "tasks": [
                    {
                        "id": "t-1",
                        "title": "Count words",
                        "stories": ["S-1"],
                        "depends_on": [],
                        "touches": ["word_count/*.py", "tests/test_word_count.py"],
                    },
                    {
                        "id": "t-2",
                        "title": "Rank the most common words",
                        "stories": ["S-2"],
                        "depends_on": ["t-1"],
                        "touches": ["word_count/*.py", "tests/test_word_count.py"],
                    },
                ],
            }
        ),
        "build.code": _envelope(
            {
                "type": "code.change",
                "schema_version": 1,
                "summary": "Add the word_count library with tests",
                "tasks": ["t-1", "t-2"],
                "stories": ["S-1", "S-2"],
                "files": [
                    {"path": "word_count/__init__.py", "content": _INIT},
                    {"path": "word_count/counter.py", "content": _COUNTER},
                    {"path": "tests/test_word_count.py", "content": _TESTS},
                ],
                "new_dependencies": [],
            },
            [
                {
                    "question": "How is text split into words?",
                    "chosen": "A regular expression that drops punctuation",
                    "alternatives": ["str.split, which keeps punctuation"],
                    "area": "internal",
                }
            ],
        ),
        "review.define": _review(),
        "review.design": _review(),
        "review.build": _review(),
    }
