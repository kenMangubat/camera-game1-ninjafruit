import json
import random

import pytest

from src.data.question_bank import QuestionBank, topic_for_score


@pytest.mark.parametrize("score, expected", [
    (0, "history"), (149, "history"), (150, "math"), (299, "math"),
    (300, "chemistry"), (5000, "chemistry"),
])
def test_thresholds(score, expected):
    assert topic_for_score(score) == expected


def test_independent_bags_and_answer_remapping():
    bank = QuestionBank(rng=random.Random(42))
    answers = {q.id: q.choices[q.answer_index] for items in bank.questions.values() for q in items}
    assert len(answers) == 36
    for _ in range(2):
        seen = set()
        for _ in range(12):
            for score, topic in [(0, "history"), (150, "math"), (300, "chemistry")]:
                q = bank.draw(score)
                assert q.topic == topic
                assert q.id not in seen
                seen.add(q.id)
                assert q.choices[q.answer_index] == answers[q.id]


def test_bad_entries_and_missing_subjects(tmp_path):
    path = tmp_path / "questions.json"
    valid = dict(topic="math", id="a", question="2 + 2?", choices=list("1234"), answer_index=3)
    path.write_text(json.dumps({"questions": [
        None, {}, valid, valid, dict(valid, id="b", answer_index=True),
        dict(valid, id="c", choices=list("1123")), dict(valid, id="d", topic=[]),
    ]}))
    bank = QuestionBank(path)
    assert [q.id for q in bank.questions["math"]] == ["a"]
    assert bank.draw(150).question == "2 + 2?"
    assert bank.draw(300).topic == "chemistry"
    assert bank.draw(0).topic == "history"


def test_missing_or_broken_file_keeps_progression(tmp_path):
    path = tmp_path / "missing.json"
    for contents in (None, "{", "null"):
        if contents:
            path.write_text(contents)
        bank = QuestionBank(path)
        assert [bank.draw(s).topic for s in (0, 150, 300)] == ["history", "math", "chemistry"]
