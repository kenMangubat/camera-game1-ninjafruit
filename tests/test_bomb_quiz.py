from unittest.mock import Mock

import pygame
import pytest

from src import config
from src.app import GameApp
from src.core.entities import Bomb, Fruit
from src.data.question_bank import QuestionBank
from src.ui.quiz_overlay import QuizOverlay
from src.ui.theme import FontBook, UIScaler


def test_quiz_guard_and_countdown():
    audio = Mock()
    viewport = pygame.Rect(640, 0, 640, 720)
    quiz = QuizOverlay(QuestionBank().draw(0), viewport)
    assert all(viewport.contains(b.rect) for b in quiz.buttons)
    quiz.update(0.4, quiz.buttons[0].rect.center, audio)
    assert quiz.remaining == 10
    assert quiz.buttons[0].progress == 0
    for _ in range(600):
        assert not quiz.update(1 / 60, None, audio)
    assert audio.play_quiz_tick.call_count == 3
    assert quiz.failure_reason == "BOMB TIMER EXPIRED"
    assert quiz.update(0.9, None, audio)


def test_half_screen_drawing_stays_inside_viewport():
    pygame.font.init()
    screen = pygame.Surface((1280, 720))
    screen.fill("white")
    other_side = screen.subsurface((0, 0, 640, 720))
    quiz = QuizOverlay(QuestionBank().draw(300), pygame.Rect(640, 0, 640, 720))
    quiz.update(0.1, None, Mock())
    quiz.draw(screen, FontBook(), UIScaler())
    assert pygame.image.tobytes(other_side, "RGB") == b"\xff" * (640 * 720 * 3)
    assert screen.get_clip() == screen.get_rect()


@pytest.mark.parametrize("result, start_score, topic", [
    ("correct", 260, "chemistry"), ("wrong", 110, "math"), ("timeout", 0, "history"),
])
def test_bomb_swipe_and_quiz_outcome(monkeypatch, result, start_score, topic):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    app = GameApp(start_vision=False, start_audio=False, start_fullscreen=False,
                  initial_state="play_sp")
    try:
        app.start()
        sp = app.active_state
        sp.calibration_gate.skip()
        arena = sp.arena
        assert arena.spawner.enable_bombs
        arena.score = start_score
        arena.spawner.until_wave = 99
        last = Fruit((730, 360), (0, 0), kind="kiwi")
        arena.targets = [Fruit((x, 360), (0, 0), kind="melon") for x in (200, 320, 440)]
        arena.targets.extend([Bomb((570, 360), (0, 0)), last])
        for t, x in [(1, 100), (1.03, 820)]:
            app.track_manager.update_detections([(x, 360)], t)
            sp.update(0.03, t, True)
            app.track_manager.advance_all_slice_segments()
        assert arena.score == start_score + 40
        assert arena.targets == [last]
        assert sp.quiz.question.topic == topic
        assert app.audio.bgm_ducked
        pos = last.pos
        sp.render(app.screen, app._effects_surf, t)
        idx = sp.quiz.question.answer_index
        if result == "wrong":
            idx = (idx + 1) % 4
        point = sp.quiz.buttons[idx].rect.center
        for _ in range(230):
            t += 0.05
            if result != "timeout":
                app.track_manager.update_detections([point], t)
            else:
                app.track_manager.tick(t, dt=0.05)
            sp.update(0.05, t, result != "timeout")
            assert last.pos == pos
            if sp.quiz is None:
                break
        assert sp.quiz is None
        assert not app.audio.bgm_ducked
        if result == "correct":
            assert arena.sub_state == "running" and arena.bombs_defused == 1
            assert arena.bomb_grace_s == config.POST_QUIZ_BOMB_GRACE_S
            bomb = Bomb((300, 360), (0, 0), gravity=0)
            arena.targets = [bomb]
            swipe = [((100, 360), (500, 360), 1000)]
            arena.update(0.01, swipe)
            assert arena.sub_state == "running"
            arena.update(0.75, None)
            arena.update(0.01, swipe)
            assert arena.sub_state == "quiz_paused"
        else:
            assert app.active_state_name == "game_over"
            assert app.high_score == start_score + 40
            assert ("EXPIRED" if result == "timeout" else "WRONG") in app.active_state.reason
            app.change_state("play_sp")
            assert sp.arena.score == 0
            assert sp.questions.draw(sp.arena.score).topic == "history"
    finally:
        app.shutdown()
