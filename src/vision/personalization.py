"""Guided index training. Keep per-trial statistics, never images or trajectories."""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
import json
import logging
from math import dist, hypot, isfinite, pi, sin, sqrt
from pathlib import Path
from random import Random
from statistics import median
from uuid import uuid4

import numpy as np

from src import config
from src.vision.distance import FAR_RATIO, RADII, replay_far
from src.vision.finger_tracks import smoothing_alpha, turning
from src.vision.index_pose import AIMS, Axis, Features, IndexPoseModel, matches_aim

Point = tuple[float, float]


@dataclass(frozen=True)
class Prompt:
    kind: str
    start: Point | None = None
    end: Point | None = None
    bend: float = 0.0
    waves: int = 1
    far: bool = False
    aim: str | None = None

    def point(self, t: float) -> Point:
        """Position on the same guide used for drawing and capture."""
        x, y = self.start
        return (x + t * (self.end[0] - x),
                y + t * (self.end[1] - y) + self.bend * sin(self.waves * pi * t))

    def gates(self) -> tuple[Point, Point]:
        t = 0.25 if self.waves == 2 else 1/3
        return self.point(t), self.point(1-t)


def prompts() -> list[Prompt]:
    """Ten aiming trials, six open-to-fist transitions and thirty directed swipes."""
    holds = [(640, 310), (640, 172), (260, 212), (1020, 212), (285, 475),
             (995, 475), (640, 510), (425, 165), (855, 165), (205, 350)]
    paths = [
        ((285, 340), (995, 340)), ((995, 340), (285, 340)),
        ((310, 185), (945, 500)), ((945, 500), (310, 185)),
        ((320, 500), (960, 185)), ((960, 185), (320, 500)),
        ((640, 180), (640, 520)), ((640, 520), (640, 180)),
        ((300, 235), (980, 235)), ((980, 235), (300, 235)),
    ]
    swipes = [Prompt("swipe", a, b) for a, b in paths] * 3
    left, right = (265, 340), (1015, 340)
    swipes[4:10] = [
        Prompt("swipe", a, b, bend, waves)
        for bend, waves in ((-180, 1), (180, 1), (-145, 2))
        for a, b in ((left, right), (right, left))
    ]
    return [Prompt("hold", target) for target in holds] + [Prompt("fist") for _ in range(6)] + swipes


STEPS = prompts()
CURVES = tuple(i for i, step in enumerate(STEPS) if step.bend)
FAR_SPOTS = ((510, 350), (755, 250), (385, 355), (760, 460),
             (515, 245), (885, 370), (485, 475), (765, 355))
ALL_STEPS = STEPS + [Prompt("hold", p, far=True) for p in FAR_SPOTS]


def session_prompts(session_id: str) -> list[Prompt]:
    """Vary targets in reachable zones. Reopening a checkpoint replays its layout."""
    rng = Random(int(session_id, 16))
    steps = ALL_STEPS.copy()
    # Pair headings with reachable locations before shuffling. Keep a natural
    # first hold and all existing checkpoint positions and validation indices.
    headings = (None, "up", "up-left", "right", "down-left", "down-right",
                "down", "toward camera", "up-right", "left")
    for i, aim in enumerate(headings):
        steps[i] = replace(steps[i], aim=aim)
    steps[1:10] = rng.sample(steps[1:10], 9)
    holds = []
    for i, step in enumerate(steps):
        if step.start is None:
            continue
        if step.far:
            # Distant hands have a smaller reach on screen. Choose a clear
            # location inside that central area, away from every earlier hold.
            choices = [(rng.randint(380, 900), rng.randint(230, 490)) for _ in range(64)]
            start = max(choices, key=lambda pt: min(dist(pt, old) for old in holds))
            steps[i] = replace(step, start=start)
            holds.append(start)
            continue
        # Shift both ends together to preserve speed, shape and direction.
        dx = rng.randint(-45, 45) if step.end else rng.randint(-18, 18)
        dy = rng.randint(-5, 5) if step.bend else rng.randint(-18, 18)
        if step.end:
            dy = min(dy, 524 - max(step.start[1], step.end[1]))
        start = (step.start[0]+dx, step.start[1]+dy)
        end = (step.end[0]+dx, step.end[1]+dy) if step.end else None
        if not end:
            holds.append(start)
        steps[i] = replace(step, start=start, end=end)
    return steps


@dataclass(frozen=True)
class Trial:
    pose: Features
    frames: int
    misses: int = 0
    jitter: float = 0.0
    gap: float = 0.0
    # Sufficient statistics for least-squares motion prediction.
    xx: float = 0.0
    xy: float = 0.0
    yy: float = 0.0
    # RMS movement per frame at each filter setting, without saving positions.
    hold_rms: tuple[float, ...] = ()
    # On a curve xx/xy/yy summarize only predictions made during a turn.
    curve: bool = False
    palm_size: float | None = None
    far_rms: tuple[float, ...] = ()
    aim: str | None = None


def normal_size(rows: list[Trial]) -> float | None:
    sizes = [t.palm_size for t in rows if t.palm_size is not None]
    return median(sizes) if len(sizes) >= 4 else None


def _hold_replay(points: list[tuple[float, Point, Features]]) -> tuple[float, ...]:
    """Replay a continuous hold at the game's uncalibrated speed threshold."""
    scores = []
    for setting in range(25, 56):
        x, y = points[0][1]
        squared = 0.0
        for (t0, _, _), (t1, (rx, ry), _) in zip(points, points[1:]):
            dx, dy = rx - x, ry - y
            speed = hypot(dx, dy) / max(1 / 120, t1 - t0)
            alpha = smoothing_alpha(speed, setting / 100, config.SMOOTH_SPEED_LOW)
            x += dx * alpha
            y += dy * alpha
            squared += (dx**2 + dy**2) * alpha**2
        scores.append(round(sqrt(squared / (len(points) - 1)), 4))
    return tuple(scores)


def _valid_pose(pose) -> bool:
    return (isinstance(pose, (list, tuple)) and len(pose) == 3
            and all(isfinite(x) and 0 <= x < 5 for x in pose))


def write_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def save_progress(trials: list[Trial], path: Path, session_id: str | None = None,
                  retries: int = 0) -> None:
    write_json(path, {"version": 1, "id": session_id or uuid4().hex, "retries": retries,
                      "trials": [asdict(t) for t in trials]})


def quality_issue(step: Prompt, t: Trial) -> str:
    if (not _valid_pose(t.pose) or type(t.frames) is not int or type(t.misses) is not int
            or t.frames < (2 if step.end else 7) or t.misses < 0
            or not all(isfinite(v) and abs(v) < 1e12 for v in (t.jitter, t.gap, t.xx, t.xy, t.yy))
            or min(t.jitter, t.gap, t.xx, t.yy) < 0 or t.xy**2 > t.xx*t.yy*1.000001
            or not isinstance(t.hold_rms, (tuple, list)) or len(t.hold_rms) not in (0, 31)
            or type(t.curve) is not bool or (t.curve and not step.bend)
            or (t.aim is not None and (t.aim not in AIMS or step.kind != "hold" or step.far))
            or (t.palm_size is not None and not .01 <= t.palm_size <= 1)
            or not isinstance(t.far_rms, (tuple, list)) or len(t.far_rms) not in (0, len(RADII))
            or not all(0 <= v <= 2000 for v in t.far_rms)
            or not all(0 <= v <= 2000 for v in t.hold_rms)):
        return "Invalid reading. Repeat this gesture"
    if step.far and (not t.palm_size or not t.far_rms or not t.hold_rms):
        return "Keep your palm and wrist visible"
    if t.curve and (t.frames < 5 or not t.xx or not t.yy):
        return "Trace the bend smoothly through both rings"
    if t.misses > t.frames or t.gap > (0.45 if step.end else 0.22):
        return "Too many gaps. Keep your hand in view"
    if step.kind == "fist":
        if t.pose[1] > 1.0:
            return "Fold your index into your fist"
    elif t.pose[1] <= 1.04 or t.pose[0] <= 0.78:
        return "Keep your index straight and try again"
    if not step.end and t.jitter > 55:
        return "Too much movement. Hold steady and retry"
    return ""


def checkpoint(path: Path) -> tuple[str, list[Trial], int]:
    """Resume older checkpoints too. Keep the valid prefix if a prompt needs a retry."""
    trials = []
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        if obj["version"] != 1 or len(obj["trials"]) > len(ALL_STEPS):
            raise ValueError("unexpected training format")
        session_id = obj.get("id", uuid4().hex)
        retries = obj.get("retries", 0)
        if not valid_id(session_id) or type(retries) is not int or retries < 0:
            raise ValueError("invalid session")
        for step, row in zip(ALL_STEPS, obj["trials"]):
            t = Trial(**row)
            if quality_issue(step, t):
                break
            trials.append(t)
        return session_id, trials, retries
    except FileNotFoundError:
        pass
    except (OSError, TypeError, ValueError, KeyError, OverflowError) as exc:
        logging.warning("Cannot resume finger training: %s", exc)
    return uuid4().hex, trials, 0


def valid_id(value: str) -> bool:
    return isinstance(value, str) and len(value) == 32 and all(c in "0123456789abcdef" for c in value)


def load_progress(path: Path) -> list[Trial]:
    return checkpoint(path)[1]


@dataclass(frozen=True)
class FingerProfile:
    pointing: Features
    folded: Features
    hold_alpha: float
    lead: float
    recovery_s: float
    freshness_s: float = 0.05
    curve_lead: float | None = None
    far_threshold: float | None = None
    far_radius: int | None = None

    def save(self, path: Path, report: dict) -> None:
        write_json(path, {"version": 1, "profile": asdict(self), "report": report})

    @classmethod
    def parse(cls, data: dict) -> FingerProfile:
        p = cls(**data)
        if (not _valid_pose(p.pointing) or not _valid_pose(p.folded)
                or not 0.25 <= p.hold_alpha <= 0.55 or not 0.25 <= p.lead <= 1.0
                or not 0.12 <= p.recovery_s <= 0.18 or not 0.05 <= p.freshness_s <= 0.12
                or (p.curve_lead is not None and not 0.25 <= p.curve_lead <= 1.0)
                or (p.far_threshold is None) != (p.far_radius is None)
                or (p.far_threshold is not None and
                    (not .01 <= p.far_threshold <= 1 or p.far_radius not in RADII))):
            raise ValueError("invalid finger profile")
        return replace(p, pointing=tuple(p.pointing), folded=tuple(p.folded))

    @classmethod
    def load(cls, path: Path) -> FingerProfile | None:
        if not path.exists():
            return None
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            if obj["version"] == 2:
                active = obj["active"]
                if type(active) is not int or not 0 <= active <= len(obj["versions"]):
                    raise ValueError("invalid profile version")
                return cls.parse(obj["versions"][active - 1]["profile"]) if active else None
            if obj["version"] == 1:
                return cls.parse(obj["profile"])
            raise ValueError("unknown profile format")
        except (OSError, TypeError, KeyError, ValueError, OverflowError, IndexError) as exc:
            logging.warning("Ignoring finger profile: %s", exc)
            return None


def _center(rows: list[Trial]) -> Features:
    return tuple(median(column) for column in zip(*(row.pose for row in rows)))


def _lead(rows: list[Trial]) -> float:
    # Regularize toward the existing predictor when few useful frames survived.
    prior = 10000.0
    fit = (sum(t.xy for t in rows) + prior * 0.58) / (sum(t.xx for t in rows) + prior)
    return min(1.0, max(0.25, fit))


# Two of each hold/fist group and two of each swipe speed. Rotate directions
# by session, independently of the measurements, and never train on these rows.
def validation_indices(session: int, curves: bool = False) -> tuple[int, ...]:
    indices = []
    for start, size in ((0, 10), (10, 6), (16, 10), (26, 10), (36, 10)):
        if start == 16 and curves:
            # Reserve one arc and one S. Older sessions keep their exact split.
            indices.extend((CURVES[session % 4], CURVES[4 + session % 2]))
            continue
        offset = (session + start // 10) % (size // 2)
        indices.extend((start + offset, start + offset + size // 2))
    return tuple(indices)


Groups = dict[str, list[Trial]]


def _split(batches: list[list[Trial]]) -> tuple[Groups, Groups]:
    train = {"hold": [], "fist": [], "swipe": [], "far": []}
    test = {"hold": [], "fist": [], "swipe": [], "far": []}
    for number, trials in enumerate(batches):
        if len(trials) not in (len(STEPS), len(ALL_STEPS)):
            raise ValueError("Complete the guided prompts before applying a profile.")
        reserved = validation_indices(number, all(trials[i].curve for i in CURVES))
        offset = len(STEPS) + number % 4
        reserved += (offset, offset + 4)
        for i, (step, t) in enumerate(zip(ALL_STEPS, trials)):
            try:
                issue = quality_issue(step, t)
            except (TypeError, OverflowError):
                issue = "Invalid reading"
            if issue:
                raise ValueError(f"Session {number+1}, gesture {i+1} - {issue}")
            (test if i in reserved else train)["far" if step.far else step.kind].append(t)
    return train, test


def _candidate(train: Groups, previous: FingerProfile | None) -> FingerProfile:
    holds, fists, swipes = train["hold"], train["fist"], train["swipe"]
    # Give holds and swipes equal influence despite their different counts.
    pointing = tuple((a+b)/2 for a, b in zip(_center(holds), _center(swipes)))
    folded = _center(fists)
    if dist(pointing, folded) < 0.18:
        raise ValueError("Poses overlap. Start over with a straight index and a closed fist.")
    motion = [t for t in swipes if not t.curve and t.xx and t.yy]
    curves = [t for t in swipes if t.curve and t.xx and t.yy]
    lead = _lead(motion) if len(motion) >= 3 else (previous.lead if previous else 0.58)
    curve_lead = _lead(curves) if len(curves) >= 3 else (previous.curve_lead if previous else None)
    jitter = median(t.jitter for t in holds)
    gap = float(np.percentile([t.gap for t in swipes], 90))
    cadence = median(t.gap for t in holds)
    freshness = min(0.12, max(0.05, cadence + 0.02))
    return FingerProfile(
        pointing, folded, round(max(0.25, 0.52 / (1 + jitter / 24)), 2),
        lead, max(0.12, min(0.18, max(gap, 1.8 * cadence) + 0.015)), freshness, curve_lead,
        previous.far_threshold if previous else None, previous.far_radius if previous else None,
    )


def _motion_error(motion: list[Trial], lead: float) -> float | None:
    residual = sum(max(0, t.yy - 2*lead*t.xy + lead**2*t.xx) for t in motion)
    return sqrt(residual / sum(t.yy for t in motion)) if motion else None


def _score(profile: FingerProfile | None, test: Groups) -> dict:
    centers = IndexPoseModel(profile).centers
    lead = profile.lead if profile else 0.58
    rates = {}
    for kind in ("hold", "fist", "swipe"):
        samples = test[kind]
        extended = kind != "fist"
        correct = sum((dist(t.pose, centers[True]) < dist(t.pose, centers[False])) == extended
                      for t in samples)
        rates[kind] = correct / len(samples)
    # Residual displacement relative to a stationary predictor. This is a
    # motion proxy, not a count of fruit hits or successful in-game swipes.
    motion = [t for t in test["swipe"] if not t.curve and t.xx and t.yy]
    curves = [t for t in test["swipe"] if t.curve and t.xx and t.yy]
    curve_lead = profile.curve_lead if profile and profile.curve_lead is not None else lead
    setting = round(100 * (profile.hold_alpha if profile else config.SMOOTH_ALPHA_MIN)) - 25

    def jitter(t: Trial) -> float:
        if (profile and profile.far_threshold and t.palm_size and t.far_rms
                and t.palm_size <= profile.far_threshold):
            return t.far_rms[RADII.index(profile.far_radius)]
        return t.hold_rms[setting]

    shake = [jitter(t) for t in test["hold"] if t.hold_rms]
    return {**rates, "pose": sum(rates.values()) / 3, "motion_count": len(motion),
            "jitter": median(shake) if shake else None,
            "far_jitter": median(map(jitter, test["far"])) if test["far"] else None,
            "error": _motion_error(motion, lead), "curve_count": len(curves),
            "curve_error": _motion_error(curves, curve_lead)}


def _regression(before: dict, after: dict) -> str:
    for kind in ("hold", "fist", "swipe"):
        if after[kind] < before[kind]:
            return f"Lower {kind} pose accuracy"
    if after["error"] is not None and after["error"] > before["error"] + 1e-9:
        return "Higher motion error"
    if after["curve_error"] is not None and after["curve_error"] > before["curve_error"] + 1e-9:
        return "Higher turn error"
    if after["jitter"] is not None and after["jitter"] > before["jitter"] + 0.01:
        return "Higher hold jitter"
    if after["far_jitter"] is not None and after["far_jitter"] > before["far_jitter"] + 0.01:
        return "Higher distance jitter"
    return ""


def _session_stats(trials: list[Trial]) -> dict:
    # Retain the old single-session diagnostic for comparison only. It never
    # selects a model or contributes parameters to the cumulative fit.
    positive, fists = trials[:10] + trials[16:], trials[10:16]
    correct = 0
    for group, other in ((positive, fists), (fists, positive)):
        other_center = _center(other)
        for i, trial in enumerate(group):
            own = _center(group[:i] + group[i+1:])
            correct += dist(trial.pose, own) < dist(trial.pose, other_center)
    return {"trials": len(trials), "frames": sum(t.frames for t in trials),
            "angles": len({t.aim for t in trials if t.aim}),
            "missing_readings": sum(t.misses for t in trials),
            "pose_leave_one_out_correct": correct,
            "hold_jitter_px": round(median(t.jitter for t in trials[:10]), 2),
            "swipes_with_motion_pairs": sum(t.xx > 0 for t in trials[16:len(STEPS)])}


def _distance_candidate(train: Groups, base: FingerProfile | None) -> FingerProfile | None:
    normal, far = normal_size(train["hold"]), normal_size(train["far"])
    if not normal or not far or far > FAR_RATIO * normal:
        return None
    # Cover typical stationary scatter without delaying large displacements.
    target = 1.5 * median(t.jitter for t in train["far"])
    radius = min(RADII, key=lambda r: abs(r - target))
    if base is None:
        centers = IndexPoseModel().centers
        base = FingerProfile(centers[True], centers[False], config.SMOOTH_ALPHA_MIN,
                             .58, config.SWIPE_RECOVERY_S)
    return replace(base, far_threshold=(normal + far) / 2, far_radius=radius)


def fit_sessions(batches: list[list[Trial]], previous: FingerProfile | None) -> tuple[FingerProfile, dict]:
    """Evaluate the exact candidate that would be deployed, without refitting."""
    if not batches:
        raise ValueError("Complete a training session first.")
    train, test = _split(batches)
    candidate = _candidate(train, previous)
    before, after = _score(previous, test), _score(candidate, test)
    # A large archive must not hide a regression in the newest session.
    recent = {k: rows[-(len(rows) // len(batches)):] for k, rows in test.items() if k != "far"}
    recent["far"] = test["far"][-2:] if len(batches[-1]) == len(ALL_STEPS) else []
    old_recent, new_recent = _score(previous, recent), _score(candidate, recent)
    reason = _regression(before, after) or _regression(old_recent, new_recent)
    if not reason and min(after["pose"], new_recent["pose"]) < 0.85:
        reason = "Low pose accuracy"
    if not reason and after["motion_count"] < 2 and candidate.lead != (previous.lead if previous else 0.58):
        reason = "Too few swipes to verify prediction"
    if not reason and after["curve_count"] < 2 and candidate.curve_lead != (previous.curve_lead if previous else None):
        reason = "Too few curves to verify turns"
    turn_gain = after["curve_count"] >= 2 and before["curve_error"] - after["curve_error"] >= 0.0001
    improved = (turn_gain or after["pose"] > before["pose"]
                or (after["error"] is not None and before["error"] - after["error"] >= 0.0001)
                or (after["jitter"] is not None and before["jitter"] - after["jitter"] >= 0.05))
    if not reason and not improved:
        reason = "No measurable gain"
    # A validated turn setting can stand on its own when unrelated changes
    # to hold smoothing, straight motion or pose classification fail.
    turn_only = False
    if (reason and previous and turn_gain and candidate.curve_lead is not None
            and min(before["pose"], old_recent["pose"]) >= 0.85):
        isolated = replace(previous, curve_lead=candidate.curve_lead)
        isolated_recent = _score(isolated, recent)
        if not _regression(old_recent, isolated_recent):
            candidate, after, new_recent = isolated, _score(isolated, test), isolated_recent
            turn_only, reason = True, ""
    decision = reason or ("Improved turns only" if turn_only else "Improved on held-out gestures")
    # A distance adjustment is independent of pose and motion fitting. It can
    # pass even if an unrelated change to the regular profile was rejected.
    distance = _distance_candidate(train, previous if reason else candidate) if recent["far"] else None
    if distance:
        checked, latest = _score(distance, test), _score(distance, recent)
        if (not _regression(before, checked) and not _regression(old_recent, latest)
                and min(checked["pose"], latest["pose"]) >= .85
                and before["far_jitter"] - checked["far_jitter"] >= .05
                and old_recent["far_jitter"] - latest["far_jitter"] >= .05
                and (reason or checked["far_jitter"] <= after["far_jitter"])):
            decision = "Improved distance only" if reason else "Improved distance and profile"
            candidate, after, new_recent, reason = distance, checked, latest, ""
    report = _session_stats(batches[-1])
    report.update(before=before, after=after, recent_before=old_recent, recent_after=new_recent,
                  accepted=not reason, reason=decision,
                  training=sum(map(len, train.values())), validation=sum(map(len, test.values())))
    return candidate, report


def fit(trials: list[Trial]) -> tuple[FingerProfile, dict]:
    """Evaluate a single session against the built-in defaults."""
    return fit_sessions([trials], None)


class Recorder:
    """Accept one labeled gesture from fresh camera measurements only."""

    def __init__(self, prompt: Prompt, reference: float | None = None):
        self.prompt = prompt
        self.reference = reference
        self.sizes: list[float] = []
        self.armed = False
        self.gates_passed = 0
        self.points: list[tuple[float, Point, Features]] = []
        self.misses = 0
        self.progress = 0.0
        self.message = "Show your index finger"
        self.rejection = ""

    def _reset(self, message: str) -> None:
        self.__init__(self.prompt, self.reference)
        self.message = message

    def _reject(self, message: str) -> None:
        self._reset(message)
        self.rejection = message

    def _swipe(self, now: float, pos: Point, pose: Features) -> Trial | None:
        """Label by measured travel, independent of the finger's angle at either end."""
        start, end = self.prompt.start, self.prompt.end
        assert start and end
        length = dist(start, end)
        curve = self.prompt.bend != 0
        near_start = dist(pos, start) <= (76 if curve else min(120, length * 0.30))
        cue = "Trace the gold line through both rings" if curve else "GO! Move to the gold END circle"
        if not self.armed:
            if not near_start:
                self.message = "Move the white dot into START"
                return None
            self.armed = True
            self.points = [(now, pos, pose)]
            self.message = cue
            return None
        if near_start:
            # Reaction time is not a failed swipe. Wait while still at START.
            self.points = [(now, pos, pose)]
            self.misses = 0
            self.gates_passed = 0
        else:
            self.points.append((now, pos, pose))
        self.progress = max(0, min(1, 1 - dist(pos, end) / length))
        self.message = cue
        if curve:
            gates = self.prompt.gates()
            if self.gates_passed < 2 and dist(pos, gates[self.gates_passed]) <= 94:
                self.gates_passed += 1
            self.progress = max(0, min(1, (pos[0] - start[0]) / (end[0] - start[0])))
        if now - self.points[0][0] > 4:
            self._reject("Return to START and try again")
            return None
        if (dist(pos, end) <= (85 if curve else min(130, length * 0.31))
                and dist(pos, self.points[0][1]) >= length * 0.50):
            if curve and self.gates_passed != 2:
                self._reject("Follow both rings in order. Try again")
                return None
            # A fast gesture can span only two camera frames. Both endpoints
            # must be measured and distinct. No predicted points are used.
            return self._summary()
        return None

    def add(self, now: float, pos: Point | None, pose: Features | None,
            palm_size: float | None = None, axis: Axis | None = None) -> Trial | None:
        p = self.prompt
        self.rejection = ""
        if not isfinite(now) or (pos and not all(map(isfinite, pos))):
            return None
        if self.points and now <= self.points[-1][0]:
            return None
        if self.points and now - self.points[-1][0] > (0.70 if self.armed and p.end else 0.22):
            self._reject("Finger lost. Try this target again")
            return None
        if not pos or pose is None or not _valid_pose(pose):
            if self.points:
                self.misses += 1
            self.message = "Finger lost. Keep your wrist in view"
            return None
        if p.end:
            return self._swipe(now, pos, pose)
        if p.aim and not matches_aim(axis, p.aim):
            message = ("Point the tip toward the lens" if p.aim == "toward camera"
                       else "Turn your index to match the arrow")
            # A flicker at the edge of the angle range needn't restart a hold.
            # Only measured, aligned frames contribute to the saved pose.
            if self.points and now - self.points[-1][0] <= .10:
                self.misses += 1
                self.message = message
            else:
                self._reset(message)
            return None
        if p.far and (not self.reference or not palm_size
                      or palm_size > self.reference * (FAR_RATIO + (.05 if self.points else 0))):
            self._reset("Step back a little with your palm facing the camera")
            return None
        straight = pose[1] > 1.04 and pose[0] > 0.78
        if p.kind == "fist":
            if not self.armed:
                self.armed = straight
                self.message = "Close your fist now" if self.armed else "Open your hand first"
                return None
            if pose[1] > 1.0:
                self.points.clear()
                self.misses = 0
                self.progress = 0
                self.message = "Fold your index into a fist"
                return None
        elif not self.armed and (not straight or dist(pos, p.start) > 76):
            self._reset("Point inside the cyan circle")
            return None
        if p.kind == "hold" and palm_size is not None and .01 <= palm_size <= 1:
            self.sizes.append(palm_size)
        self.points.append((now, pos, pose))
        elapsed = now - self.points[0][0]
        self.message = "Hold your fist steady" if self.armed else "Hold your finger steady"
        self.progress = min(1, elapsed / 0.72)
        if elapsed < 0.72 or len(self.points) < 7:
            return None
        return self._summary()

    def _summary(self) -> Trial | None:
        curve = bool(self.prompt.bend)
        if self.prompt.end:
            path = sum(dist(a[1], b[1]) for a, b in zip(self.points, self.points[1:]))
            if curve:
                guide = [self.prompt.point(i / 40) for i in range(41)]
                travel = sum(abs(a[1][0] - b[1][0]) for a, b in zip(self.points, self.points[1:]))
                if (travel > 1.4 * dist(self.prompt.start, self.prompt.end)
                        or any(min(dist(pos, g) for g in guide) > 115 for _, pos, _ in self.points)):
                    self._reject("Stay near the gold line and move forward")
                    return None
            elif path > 2.2 * dist(self.points[0][1], self.points[-1][1]):
                self._reject("Swipe directly from START to END")
                return None
        poses = [p for _, _, p in self.points if self.prompt.kind == "fist" or p[1] > 1.04]
        if len(poses) * 2 < len(self.points):
            self._reject("Keep your index straight and try again")
            return None
        pose = tuple(median(col) for col in zip(*poses))
        center = tuple(median(col) for col in zip(*(xy for _, xy, _ in self.points)))
        jitter = float(np.percentile([dist(xy, center) for _, xy, _ in self.points], 75))
        gap = xx = xy = yy = 0.0
        vx = vy = 0.0
        was_turning = False
        for (t0, a, _), (t1, b, _) in zip(self.points, self.points[1:]):
            dt = t1 - t0
            if dist(a, b) > config.SWIPE_MAX_RECOVERY_SPEED * dt:
                self._reject("Tracking jumped. Repeat this gesture")
                return None
            gap = max(gap, dt)
            dx, dy = b[0] - a[0], b[1] - a[1]
            # Only use information available BEFORE the displacement being
            # predicted. At runtime the same turn test picks the lead.
            usable = (dt <= 0.15 and was_turning) if curve else (
                dt <= 0.1 and hypot(vx, vy) >= config.SWIPE_MIN_SPEED)
            if usable:
                xx += (vx*vx + vy*vy) * dt**2
                xy += (vx*dx + vy*dy) * dt
                yy += dx*dx + dy*dy
            was_turning = turning(vx, vy, dx/dt, dy/dt, dt)
            vx, vy = 0.3*vx + 0.7*dx/dt, 0.3*vy + 0.7*dy/dt
        replay = _hold_replay(self.points) if self.prompt.kind == "hold" else ()
        span = median(self.sizes) if len(self.sizes) >= 4 else None
        if self.prompt.far and span and span > self.reference * FAR_RATIO:
            self._reset("Step back a little, then try this spot again")
            return None
        far_rms = replay_far(self.points) if span else ()
        trial = Trial(pose, len(self.points), self.misses, jitter, gap, xx, xy, yy, replay, curve,
                      span, far_rms, self.prompt.aim)
        issue = quality_issue(self.prompt, trial)
        if issue:
            self._reject(issue)
            return None
        return trial
