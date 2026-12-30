"""Score-based trivia with a separate shuffle bag for each subject."""
from dataclasses import dataclass, replace
import json
import logging
from pathlib import Path
import random

from src import config

TOPICS = {"history": "Philippine History", "math": "Basic Mathematics", "chemistry": "Chemistry"}


def topic_for_score(score: int) -> str:
    if score >= config.QUIZ_CHEMISTRY_SCORE:
        return "chemistry"
    if score >= config.QUIZ_MATH_SCORE:
        return "math"
    return "history"


@dataclass(frozen=True)
class Question:
    id: str
    topic: str
    question: str
    choices: tuple[str, ...]
    answer_index: int

    @classmethod
    def parse(cls, row: dict) -> "Question":
        def clean(value: str, limit: int) -> str:
            if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
                raise ValueError("invalid text")
            return value.strip()

        topic = row["topic"]
        choices = row["choices"]
        answer = row["answer_index"]
        if topic not in TOPICS or not isinstance(choices, list) or len(choices) != 4:
            raise ValueError("expected a known topic and four choices")
        labels = tuple(clean(label, 28) for label in choices)
        if len(set(map(str.casefold, labels))) != 4 or type(answer) is not int or not 0 <= answer < 4:
            raise ValueError("duplicate choices or invalid answer index")
        return cls(clean(row["id"], 64), topic, clean(row["question"], 90), labels, answer)


_FALLBACK = (
    Question("h1", "history", "Who wrote Noli Me Tangere?",
             ("José Rizal", "Juan Luna", "Marcelo del Pilar", "Emilio Jacinto"), 0),
    Question("h2", "history", "When is Philippine Independence Day?",
             ("June 12", "July 4", "May 1", "August 21"), 0),
    Question("m1", "math", "What is 8 × 6?", ("48", "42", "56", "64"), 0),
    Question("m2", "math", "What is 45 ÷ 5?", ("9", "8", "7", "6"), 0),
    Question("c1", "chemistry", "Which element has the symbol O?",
             ("Oxygen", "Gold", "Carbon", "Neon"), 0),
    Question("c2", "chemistry", "Which element has the symbol C?",
             ("Carbon", "Calcium", "Copper", "Chlorine"), 0),
)


class QuestionBank:
    def __init__(self, path: Path = config.QUESTIONS_PATH, rng: random.Random | None = None):
        self.rng = rng or random.Random()
        self.questions: dict[str, list[Question]] = {topic: [] for topic in TOPICS}
        self._bags: dict[str, list[Question]] = {topic: [] for topic in TOPICS}
        try:
            rows = json.loads(path.read_text(encoding="utf-8-sig"))["questions"]
            if not isinstance(rows, list):
                raise ValueError("expected a list of questions")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logging.warning("Cannot load %s: %s", path, exc)
            rows = []

        seen = set()
        for i, row in enumerate(rows):
            try:
                item = Question.parse(row)
                if item.id in seen:
                    raise ValueError("duplicate ID")
            except (KeyError, ValueError, TypeError) as exc:
                logging.warning("Skipping question %d in %s: %s", i + 1, path, exc)
                continue
            self.questions[item.topic].append(item)
            seen.add(item.id)
        for topic, items in self.questions.items():
            if not items:
                logging.warning("Using built-in %s questions", topic)
                items.extend(item for item in _FALLBACK if item.topic == topic)

    def draw(self, score: int) -> Question:
        topic = topic_for_score(score)
        bag = self._bags[topic]
        if not bag:
            bag.extend(self.questions[topic])
            self.rng.shuffle(bag)
        item = bag.pop()
        choices = list(item.choices)
        self.rng.shuffle(choices)
        correct = item.choices[item.answer_index]
        return replace(item, choices=tuple(choices), answer_index=choices.index(correct))
