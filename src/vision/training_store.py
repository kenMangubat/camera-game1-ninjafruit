"""Local gesture archive. The profile file is the atomic commit point."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
from pathlib import Path

from src.vision.personalization import (
    ALL_STEPS, STEPS, FingerProfile, Trial, fit_sessions, valid_id, write_json,
)


def _read(path: Path) -> dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid training file")
    return data


@dataclass
class TrainingStore:
    path: Path
    active: int = 0  # Zero denotes the built-in defaults.
    versions: list[dict] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)

    @classmethod
    def load(cls, path: Path) -> TrainingStore:
        store = cls(path)
        if not path.exists():
            return store
        try:
            data = _read(path)
            if data["version"] == 1:
                # Legacy profiles have no raw trials. Preserve the original
                # settings and report as a rollback target, never invent samples.
                FingerProfile.parse(data["profile"])
                return cls(path, 1, [{"profile": data["profile"], "parent": 0,
                                      "legacy_report": data.get("report")}])
            if data["version"] != 2:
                raise ValueError("Unknown profile version")
            store = cls(path, data["active"], data["versions"], data["history"])
            if (not isinstance(store.history, list) or not isinstance(store.versions, list)
                    or type(store.active) is not int or not 0 <= store.active <= len(store.versions)):
                raise ValueError("Invalid training history")
            for i, version in enumerate(store.versions):
                FingerProfile.parse(version["profile"])
                if type(version["parent"]) is not int or not 0 <= version["parent"] <= i:
                    raise ValueError("Invalid rollback target")
            seen = set()
            for entry in store.history:
                key = entry["id"]
                if (not valid_id(key) or key in seen or not isinstance(entry["date"], str)
                        or type(entry["retries"]) is not int or entry["retries"] < 0
                        or type(entry["accepted"]) is not bool or not isinstance(entry["reason"], str)
                        or entry["trials"] not in (len(STEPS), len(ALL_STEPS))
                        or not 0 <= entry["result"] <= len(store.versions)):
                    raise ValueError("Invalid session record")
                for score in (entry["before"], entry["after"]):
                    if not 0 <= score["pose"] <= 1 or not 0 <= score["swipe"] <= 1:
                        raise ValueError("Invalid pose score")
                    if score["error"] is not None and not 0 <= score["error"] < float("inf"):
                        raise ValueError("Invalid prediction score")
                    if score.get("curve_error") is not None and not 0 <= score["curve_error"] < float("inf"):
                        raise ValueError("Invalid turn prediction score")
                    if score["jitter"] is not None and not 0 <= score["jitter"] <= 2000:
                        raise ValueError("Invalid jitter score")
                    if score.get("far_jitter") is not None and not 0 <= score["far_jitter"] <= 2000:
                        raise ValueError("Invalid distance jitter")
                seen.add(key)
        except (KeyError, ValueError, TypeError, OverflowError) as exc:
            raise ValueError("Cannot read training history. Original file preserved.") from exc
        return store

    @property
    def profile(self) -> FingerProfile | None:
        return FingerProfile.parse(self.versions[self.active - 1]["profile"]) if self.active else None

    @property
    def parent(self) -> int:
        return self.versions[self.active - 1]["parent"] if self.active else 0

    def _commit(self, active: int, versions: list[dict], history: list[dict]) -> None:
        write_json(self.path, {"version": 2, "active": active, "versions": versions, "history": history})
        self.active, self.versions, self.history = active, versions, history

    def restore(self) -> None:
        if not self.active:
            raise ValueError("Already using the default settings")
        self._commit(self.parent, self.versions, self.history)

    def _batch_path(self, key: str) -> Path:
        return self.path.parent / f"{self.path.stem}_sessions" / f"{key}.json"

    def _batch(self, key: str, count: int) -> list[Trial]:
        try:
            data = _read(self._batch_path(key))
            if data["version"] != 1 or data["id"] != key:
                raise ValueError("Session mismatch")
            rows = data["trials"]
            if not isinstance(rows, list) or len(rows) != count:
                raise ValueError("Incomplete session")
            return [Trial(**row) for row in rows]
        except (KeyError, TypeError, OSError, ValueError, OverflowError) as exc:
            raise ValueError(f"Cannot read saved session {key[:8]}. Current profile preserved.") from exc

    def complete(self, key: str, trials: list[Trial], retries: int) -> dict:
        if not valid_id(key) or type(retries) is not int or retries < 0:
            raise ValueError("Invalid session metadata")
        for entry in self.history:
            if entry["id"] == key:
                return entry  # Interrupted after commit but before clearing progress.
        batches = [self._batch(item["id"], item["trials"]) for item in self.history]
        candidate, report = fit_sessions([*batches, trials], self.profile)
        versions, active = self.versions, self.active
        if report["accepted"]:
            versions = [*versions, {"profile": asdict(candidate), "parent": active, "id": key}]
            active = len(versions)
        report.update(id=key, retries=retries, date=datetime.now().isoformat(timespec="minutes"),
                      previous=self.active, result=active)

        # A failed manifest write leaves the old profile intact. Retrying
        # overwrites only this uncommitted batch with the same checkpoint ID.
        batch = self._batch_path(key)
        batch.parent.mkdir(parents=True, exist_ok=True)
        write_json(batch, {"version": 1, "id": key, "trials": [asdict(t) for t in trials]})
        self._commit(active, versions, [*self.history, report])
        return report
