"""Shared-webcam match tests, using the same landmark mailbox as live play."""
import pygame
import pytest

from src.app import GameApp
from src.core.entities import Bomb, Fruit
from src.core.spawner import MatchSpawner, MatchWaveSeed
from src.vision import LandmarksSnapshot


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    monkeypatch.setenv("SDL_AUDIODRIVER", "dummy")
    game = GameApp(start_vision=False, start_audio=False, start_fullscreen=False,
                   initial_state="play_1v1")
    game.start()
    try:
        yield game
    finally:
        game.shutdown()


def frame(app, *points, dt=1/30):
    n = app._last_det_seq + 1
    tips = tuple((x/1280, y/720) for x, y in points)
    app._landmarks_slot.put(LandmarksSnapshot(tips, n, n, int(n*1e9/30), 1280, 720))
    app.step(dt, n/30)


def active_match(app):
    state = app.active_state
    state.phase = "playing"
    for arena in state.arenas:
        arena.spawner.index = len(arena.spawner.schedule.events)
    return state


def test_two_hands_ready_then_countdown(app):
    state = app.active_state
    for _ in range(18):
        frame(app, (320, 350))
    assert state.phase == "ready"
    for _ in range(15):
        frame(app, (320, 350), (960, 350))
    assert state.phase == "countdown"
    assert state.remaining_s == 60 and not state.left_arena.targets
    for _ in range(94):
        frame(app, (320, 350), (960, 350))
    assert state.phase == "playing"
    assert 59 < state.remaining_s < 60
    assert state.left_arena.targets and state.right_arena.targets


def test_identical_wave_schedule_despite_independent_updates():
    schedule = MatchWaveSeed.generate(42)
    left, right = [MatchSpawner(pygame.Rect(x, 0, 640, 720), schedule) for x in (0, 640)]
    a = [body for _ in range(1800) for body in left.update(1/30, 7)]
    b = [body for _ in range(3600) for body in right.update(1/60, 1)]
    assert len(a) == len(b) == len(schedule.events)
    assert any(isinstance(t, Bomb) for t in a)
    for first, second in zip(a, b):
        assert first is not second
        assert getattr(first, "kind", "bomb") == getattr(second, "kind", "bomb")
        assert second.pos == pytest.approx((first.pos[0]+640, first.pos[1]))
        assert second.prev_pos == second.pos
        assert first.velocity == second.velocity


def test_duel_waves_start_gently_and_stay_small():
    for seed in range(20):
        waves = []
        previous = None
        for when, body in MatchWaveSeed.generate(seed).events:
            if previous is None or when - previous > 1:
                if waves:
                    assert 2.40 <= when - waves[-1][0] <= 2.70
                assert isinstance(body, Fruit)
                waves.append([when, 1])
            else:
                assert when - previous == pytest.approx(0.50)
                waves[-1][1] += 1
            previous = when
        assert len(waves) == 24
        assert [count for _, count in waves[:2]] == [1, 1]
        assert all(1 <= count <= 2 for _, count in waves)


def test_duel_never_crowds_a_lane_even_without_slicing():
    lane = pygame.Rect(0, 0, 640, 720)
    for seed in range(20):
        spawner = MatchSpawner(lane, MatchWaveSeed.generate(seed))
        active = []
        for _ in range(60 * 30):
            active.extend(spawner.update(1/30))
            assert len(active) <= 2
            assert sum(isinstance(body, Bomb) for body in active) <= 1
            for body in active:
                body.update(1/30)
            active = [body for body in active if not body.fallen(lane.bottom + 54)]


def test_full_clock_reaches_tie_and_minimizing_freezes_it(app):
    state = active_match(app)
    # Process initial window focus before the minimize event.
    pygame.event.post(pygame.event.Event(pygame.WINDOWMINIMIZED))
    app.step(0.05, 1)
    assert state.remaining_s == 60
    app._on_restored()
    for i in range(3599):
        state.update(1/60, i/60, False)
    assert app.active_state is state
    assert state.remaining_s == pytest.approx(1/60)
    state.update(1/60, 60, False)
    assert app.active_state.headline == "IT'S A TIE!"
    assert len(app.active_state.confetti) > 0


def test_timeout_locks_one_score_while_other_side_keeps_advancing(app):
    state = active_match(app)
    state.left_arena.targets = [Bomb((320, 360), (0, 0), gravity=0)]
    frame(app, (120, 360), (920, 360))
    frame(app, (490, 360), (920, 360))
    for i in range(700):
        now = 0.07 + i/60
        app.track_manager.tick(now, dt=1/60)
        state.update(1/60, now, False)
    assert state.left_arena.defeat_reason == "BOMB TIMER EXPIRED"
    assert not app.audio.bgm_ducked
    assert state.right_arena.spawner.elapsed_s > 11
    assert state.remaining_s > 48


def test_crossing_alone_cannot_play_opponents_lane(app):
    state = active_match(app)
    state.right_arena.targets = [Fruit((880, 370), (0, 0), gravity=0, kind="kiwi")]
    for x in (220, 570, 705, 1000, 875, 420):
        frame(app, (x, 370))
    assert state.right_arena.score == 0
    assert len(state.right_arena.targets) == 1


def test_quiz_freezes_only_one_lane_and_other_scores(app):
    state = active_match(app)
    a, b = state.arenas
    a.targets = [Bomb((325, 360), (0, 0), gravity=0)]
    a.score = 150
    frame(app, (135, 360), (770, 360))
    frame(app, (500, 360), (770, 360))
    assert state.quizzes[0].question.topic == "math"
    assert state.quizzes[0].compact and state.quizzes[1] is None
    assert app.audio.bgm_ducked
    frozen, clock = a.spawner.elapsed_s, state.remaining_s
    b.targets = [Fruit((940, 360), (0, 0), gravity=0, kind="berry")]
    frame(app, (1120, 360), (500, 360))
    assert a.spawner.elapsed_s == frozen
    assert b.score == 10 and state.remaining_s < clock
    quiz = state.quizzes[0]
    wrong = quiz.buttons[(quiz.question.answer_index + 1) % 4].rect.center
    for _ in range(77):
        frame(app, wrong, (1100, 360))
    assert a.is_eliminated and not b.is_eliminated
    assert not app.audio.bgm_ducked
    assert a.score == 150 and state.remaining_s > 50
    state.remaining_s = 0.01
    frame(app)
    assert app.active_state.winner == 1
    assert app.active_state.stats[0].status == "KNOCKED OUT BY BOMB"


def test_simultaneous_bombs_and_unanswered_question_at_time_up(app):
    state = active_match(app)
    for i, arena in enumerate(state.arenas):
        arena.targets = [Bomb((320 + 640*i, 360), (0, 0), gravity=0)]
        arena.score = 300
    frame(app, (110, 360), (750, 360))
    frame(app, (490, 360), (1130, 360))
    left, right = state.quizzes
    assert left is not right and left.question.topic == right.question.topic == "chemistry"
    correct = left.buttons[left.question.answer_index].rect.center
    for _ in range(60):
        frame(app, correct, (1080, 250))
    assert state.left_arena.bombs_defused == 1 and state.left_arena.bomb_grace_s > 0
    assert state.right_arena.sub_state == "quiz_paused" and app.audio.bgm_ducked
    state.remaining_s = 0.01
    frame(app)
    assert app.active_state_name == "match_result"
    assert app.active_state.headline == "IT'S A TIE!"
    assert app.active_state.stats[1].status == "SURVIVED 60s"
    assert not app.audio.bgm_ducked


def test_both_out_of_lives_end_early_after_one_second(app):
    state = active_match(app)
    for i, arena in enumerate(state.arenas):
        arena.score = i*10
        arena.targets = [Fruit((320 + i*640, 780), (0, 300), kind="kiwi") for _ in range(3)]
    for _ in range(22):
        frame(app)
    assert all(a.is_eliminated for a in state.arenas)
    assert app.active_state_name == "play_1v1"
    for _ in range(27):
        frame(app)
    assert app.active_state_name == "match_result"
    assert app.active_state.headline == "PLAYER 2 WINS!"
    assert all(s.status == "OUT OF LIVES" for s in app.active_state.stats)


@pytest.mark.parametrize("button,destination", [(0, "play_1v1"), (1, "menu")])
def test_hands_free_result_actions(app, button, destination):
    state = active_match(app)
    state.left_arena.score = 90
    state.remaining_s = 0.01
    original = state.left_arena.spawner.schedule
    frame(app)
    result = app.active_state
    target = result.buttons[button].rect.center
    for _ in range(55):
        frame(app, (100, 250), target)
        if app.active_state_name == destination:
            break
    assert app.active_state_name == destination
    if destination == "play_1v1":
        assert state.phase == "ready" and state.remaining_s == 60
        assert all(a.score == 0 and a.lives == 3 for a in state.arenas)
        assert state.left_arena.spawner.schedule is not original
    else:
        assert app.track_manager.single_hand_mode
