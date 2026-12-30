"""Guided index training. Keep per-trial statistics, never images or trajectories."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
from math import dist, hypot, isfinite
from pathlib import Path
from statistics import median

import numpy as np

from src import config
from src.vision.index_pose import Features

Point = tuple[float, float]


@dataclass(frozen=True)
class Prompt:
    kind: str
    start: Point | None = None
    end: Point | None = None


def prompts() -> list[Prompt]:
    """Ten aiming trials, six open-to-fist transitions and thirty directed swipes."""
    holds = [(640, 310), (640, 136), (330, 230), (950, 230), (360, 460),
             (920, 460), (640, 425), (640, 136), (640, 530), (640, 310)]
    paths = [
        ((285, 340), (995, 340)), ((995, 340), (285, 340)),
        ((310, 185), (945, 500)), ((945, 500), (310, 185)),
        ((320, 500), (960, 185)), ((960, 185), (320, 500)),
        ((640, 180), (640, 520)), ((640, 520), (640, 180)),
        ((300, 235), (980, 235)), ((980, 235), (300, 235)),
    ]
    return ([Prompt("hold", target) for target in holds]
            + [Prompt("fist") for _ in range(6)]
            + [Prompt("swipe", a, b) for a, b in paths] * 3)


STEPS = prompts()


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


def _valid_pose(pose) -> bool:
    return len(pose) == 3 and all(isfinite(x) and 0 <= x < 5 for x in pose)


def _write(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(obj, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def save_progress(trials: list[Trial], path: Path) -> None:
    _write(path, {"version": 1, "trials": [asdict(t) for t in trials]})


def load_progress(path: Path) -> list[Trial]:
    if not path.exists():
        return []
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        trials = [Trial(**row) for row in obj["trials"]]
        if obj["version"] != 1 or len(trials) > len(STEPS):
            raise ValueError("unexpected training format")
        for step, t in zip(STEPS, trials):
            if (not _valid_pose(t.pose) or t.frames < (2 if step.end else 4)
                    or not all(isfinite(v) for v in (t.jitter, t.gap, t.xx, t.xy, t.yy, t.misses))):
                raise ValueError("invalid training sample")
        return trials
    except (OSError, TypeError, ValueError, KeyError) as exc:
        logging.warning("Cannot resume finger training: %s", exc)
        return []


@dataclass(frozen=True)
class FingerProfile:
    pointing: Features
    folded: Features
    hold_alpha: float
    lead: float
    recovery_s: float
    freshness_s: float = 0.05

    def save(self, path: Path, report: dict) -> None:
        _write(path, {"version": 1, "profile": asdict(self), "report": report})

    @classmethod
    def load(cls, path: Path) -> FingerProfile | None:
        if not path.exists():
            return None
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            p = cls(**obj["profile"])
            if (obj["version"] != 1 or not _valid_pose(p.pointing) or not _valid_pose(p.folded)
                    or not 0.25 <= p.hold_alpha <= 0.55 or not 0.25 <= p.lead <= 1.0
                    or not 0.12 <= p.recovery_s <= 0.18 or not 0.05 <= p.freshness_s <= 0.12):
                raise ValueError("invalid finger profile")
            return p
        except (OSError, TypeError, KeyError, ValueError) as exc:
            logging.warning("Ignoring finger profile: %s", exc)
            return None


def _center(rows: list[Trial]) -> Features:
    return tuple(median(column) for column in zip(*(row.pose for row in rows)))


def _lead(rows: list[Trial]) -> float:
    # Regularize toward the existing predictor when few useful frames survived.
    prior = 10000.0
    fit = (sum(t.xy for t in rows) + prior * 0.58) / (sum(t.xx for t in rows) + prior)
    return min(1.0, max(0.25, fit))


def fit(trials: list[Trial]) -> tuple[FingerProfile, dict]:
    """Fit per-gesture medians and check motion prediction on held-out swipes."""
    if len(trials) != len(STEPS):
        raise ValueError("Complete all 46 prompts before applying a profile.")
    holds = trials[:10]
    fists = trials[10:16]
    swipes = trials[16:]
    positive = holds + swipes
    correct = 0
    for group, other in ((positive, fists), (fists, positive)):
        for i, trial in enumerate(group):
            own = _center(group[:i] + group[i+1:])
            correct += dist(trial.pose, own) < dist(trial.pose, _center(other))
    if correct < 40 or dist(_center(positive), _center(fists)) < 0.18:
        raise ValueError("The two poses overlap. Repeat training with a straight index and a closed fist.")

    def error(t: Trial, lead: float) -> float:
        return max(0, t.yy - 2 * lead * t.xy + lead * lead * t.xx)

    baseline = sum(error(t, 0.58) for t in swipes)
    held_out = sum(error(t, _lead(swipes[:i] + swipes[i+1:])) for i, t in enumerate(swipes))
    lead = _lead(swipes) if held_out < baseline else 0.58
    jitter = median(t.jitter for t in holds)
    gap = float(np.percentile([t.gap for t in swipes], 90))
    cadence = median(t.gap for t in holds)
    freshness = min(0.12, max(0.05, cadence + 0.02))
    profile = FingerProfile(
        _center(positive), _center(fists), max(0.25, 0.52 / (1 + jitter / 24)),
        lead, max(0.12, min(0.18, max(gap, 1.8 * cadence) + 0.015)), freshness,
    )
    return profile, {
        "trials": len(trials), "frames": sum(t.frames for t in trials),
        "missing_readings": sum(t.misses for t in trials),
        "pose_leave_one_out_correct": correct, "hold_jitter_px": round(jitter, 2),
        "swipes_with_motion_pairs": sum(t.xx > 0 for t in swipes),
        "motion_validation_error_ratio": round(held_out / baseline, 4) if baseline else None,
    }


class Recorder:
    """Accept one labeled gesture from fresh camera measurements only."""

    def __init__(self, prompt: Prompt):
        self.prompt = prompt
        self.armed = False
        self.points: list[tuple[float, Point, Features]] = []
        self.misses = 0
        self.progress = 0.0
        self.message = "Show your index finger"

    def _reset(self, message: str) -> None:
        self.__init__(self.prompt)
        self.message = message

    def _swipe(self, now: float, pos: Point, pose: Features) -> Trial | None:
        """Label by measured travel, independent of the finger's angle at either end."""
        start, end = self.prompt.start, self.prompt.end
        assert start and end
        length = dist(start, end)
        near_start = dist(pos, start) <= min(120, length * 0.30)
        if not self.armed:
            if not near_start:
                self.message = "Move the white dot into START"
                return None
            self.armed = True
            self.points = [(now, pos, pose)]
            self.message = "GO! Move to the gold END circle"
            return None
        if near_start:
            # Reaction time is not a failed swipe. Wait while still at START.
            self.points = [(now, pos, pose)]
            self.misses = 0
        else:
            self.points.append((now, pos, pose))
        self.progress = max(0, min(1, 1 - dist(pos, end) / length))
        self.message = "GO! Move to the gold END circle"
        if now - self.points[0][0] > 4:
            self._reset("Return to START and try again")
            return None
        if (dist(pos, end) <= min(130, length * 0.31)
                and dist(pos, self.points[0][1]) >= length * 0.50):
            # A fast gesture can span only two camera frames. Both endpoints
            # must be measured and distinct. No predicted points are used.
            return self._summary()
        return None

    def add(self, now: float, pos: Point | None, pose: Features | None) -> Trial | None:
        p = self.prompt
        if self.points and now <= self.points[-1][0]:
            return None
        if self.points and now - self.points[-1][0] > (0.70 if self.armed and p.end else 0.22):
            self._reset("Finger lost. Try this target again")
        if not pos or pose is None or not _valid_pose(pose):
            if self.points:
                self.misses += 1
            self.message = "Finger lost. Keep your wrist in view"
            return None
        if p.end:
            return self._swipe(now, pos, pose)
        straight = pose[1] > 1.04 and pose[0] > 0.78
        if p.kind == "fist":
            if not self.armed:
                self.armed = straight
                self.message = "Close your fist now" if self.armed else "Open your hand first"
                return None
            if pose[1] > 1.0:
                self.points.clear()
                self.progress = 0
                self.message = "Fold your index into a fist"
                return None
        elif not self.armed and (not straight or dist(pos, p.start) > 76):
            self._reset("Point inside the cyan circle")
            return None
        self.points.append((now, pos, pose))
        elapsed = now - self.points[0][0]
        self.message = "Hold your fist steady" if self.armed else "Hold your finger steady"
        self.progress = min(1, elapsed / 0.72)
        if elapsed < 0.72 or len(self.points) < 7:
            return None
        return self._summary()

    def _summary(self) -> Trial:
        poses = [p for _, _, p in self.points if self.prompt.kind == "fist" or p[1] > 1.04]
        if not poses:
            poses = [p for _, _, p in self.points]
        pose = tuple(median(col) for col in zip(*poses))
        center = tuple(median(col) for col in zip(*(xy for _, xy, _ in self.points)))
        jitter = float(np.percentile([dist(xy, center) for _, xy, _ in self.points], 75))
        gap = xx = xy = yy = 0.0
        vx = vy = 0.0
        for (t0, a, _), (t1, b, _) in zip(self.points, self.points[1:]):
            dt = t1 - t0
            gap = max(gap, dt)
            dx, dy = b[0] - a[0], b[1] - a[1]
            if dt <= 0.1 and hypot(vx, vy) >= config.SWIPE_MIN_SPEED:
                xx += (vx*vx + vy*vy) * dt**2
                xy += (vx*dx + vy*dy) * dt
                yy += dx*dx + dy*dy
            vx, vy = 0.3*vx + 0.7*dx/dt, 0.3*vy + 0.7*dy/dt
        return Trial(pose, len(self.points), self.misses, jitter, gap, xx, xy, yy)
