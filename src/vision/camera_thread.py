"""Thread 1: DirectShow webcam capture, mirror flip, RGB conversion into LatestFrameSlot. See ARCHITECTURE.md 5. (Task 1)"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import sys
import threading
import time

import cv2
import numpy as np

from src import config


class CameraStatus(Enum):
    INITIALIZING = "initializing"
    CONNECTED = "connected"
    DISCONNECTED = "disconnected"
    STOPPED = "stopped"


@dataclass(frozen=True)
class FrameSnapshot:
    rgb_frame: np.ndarray
    seq_id: int
    timestamp_ns: int
    width: int
    height: int


class LatestFrameSlot:
    """Thread-safe single-slot mailbox that drops stale unread frames without lost wakeups."""

    def __init__(self) -> None:
        self._cond = threading.Condition()
        self._snapshot: FrameSnapshot | None = None

    def put(self, snapshot: FrameSnapshot) -> None:
        with self._cond:
            self._snapshot = snapshot
            self._cond.notify_all()

    def get(self) -> FrameSnapshot | None:
        with self._cond:
            return self._snapshot

    def wait_for_new(self, last_seq_id: int, timeout: float = 0.1) -> FrameSnapshot | None:
        with self._cond:
            if self._snapshot is None or self._snapshot.seq_id <= last_seq_id:
                self._cond.wait(timeout=timeout)
            snap = self._snapshot
            if snap is not None and snap.seq_id > last_seq_id:
                return snap
            return None

    def wake(self) -> None:
        with self._cond:
            self._cond.notify_all()


class CameraCaptureThread(threading.Thread):
    """Daemon thread reading mirrored RGB frames from the webcam with zero backlog."""

    def __init__(
        self,
        frame_slot: LatestFrameSlot,
        stop_event: threading.Event,
        camera_index: int = config.CAMERA_INDEX,
        req_width: int = config.CAMERA_REQ_WIDTH,
        req_height: int = config.CAMERA_REQ_HEIGHT,
        req_fps: int = config.CAMERA_REQ_FPS,
    ) -> None:
        super().__init__(name="CameraCaptureThread", daemon=True)
        self._frame_slot = frame_slot
        self._stop_event = stop_event
        self._camera_index = camera_index
        self._req_width = req_width
        self._req_height = req_height
        self._req_fps = req_fps

        self._status_lock = threading.Lock()
        self._status = CameraStatus.INITIALIZING
        self._fps: float = 0.0
        self._seq_id: int = 0

    @property
    def status(self) -> CameraStatus:
        with self._status_lock:
            return self._status

    @property
    def fps(self) -> float:
        with self._status_lock:
            return self._fps

    def _set_status(self, status: CameraStatus) -> None:
        with self._status_lock:
            self._status = status

    def _set_fps(self, fps: float) -> None:
        with self._status_lock:
            self._fps = fps

    def _open_capture(self) -> cv2.VideoCapture | None:
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if sys.platform == "win32" else [cv2.CAP_ANY]
        for backend in backends:
            cap = cv2.VideoCapture(self._camera_index, backend)
            if cap is not None and cap.isOpened():
                mjpg = cv2.VideoWriter_fourcc(*"MJPG")
                cap.set(cv2.CAP_PROP_FOURCC, mjpg)
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, self._req_width)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self._req_height)
                # Re-assert MJPG + FPS after resolution change (Windows UVC drivers often reset to 30Hz YUY2)
                cap.set(cv2.CAP_PROP_FOURCC, mjpg)
                cap.set(cv2.CAP_PROP_FPS, self._req_fps)
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                return cap
            if cap is not None:
                cap.release()
        return None

    def run(self) -> None:
        # As in AI Finger Counter, keep OpenCV from competing with MediaPipe.
        cv2.setNumThreads(config.OPENCV_THREADS)
        cap: cv2.VideoCapture | None = None
        last_good_s = time.perf_counter()
        fps_window_start = time.perf_counter()
        fps_frames = 0

        try:
            while not self._stop_event.is_set():
                if cap is None or not cap.isOpened():
                    self._set_status(CameraStatus.DISCONNECTED if self._seq_id > 0 else CameraStatus.INITIALIZING)
                    cap = self._open_capture()
                    if cap is None:
                        self._set_status(CameraStatus.DISCONNECTED)
                        self._set_fps(0.0)
                        self._stop_event.wait(timeout=config.CAMERA_RETRY_INTERVAL_S)
                        continue
                    last_good_s = time.perf_counter()
                    fps_window_start = last_good_s
                    fps_frames = 0

                ok, bgr = cap.read()
                now_s = time.perf_counter()
                if not ok or bgr is None or bgr.size == 0:
                    if now_s - last_good_s > config.CAMERA_STALE_TIMEOUT_S:
                        self._set_status(CameraStatus.DISCONNECTED)
                        self._set_fps(0.0)
                        cap.release()
                        cap = None
                        self._stop_event.wait(timeout=config.CAMERA_RETRY_INTERVAL_S)
                    else:
                        time.sleep(0.005)
                    continue

                last_good_s = now_s
                self._set_status(CameraStatus.CONNECTED)

                flipped = cv2.flip(bgr, 1)
                rgb = np.ascontiguousarray(cv2.cvtColor(flipped, cv2.COLOR_BGR2RGB))
                h, w = rgb.shape[:2]

                self._seq_id += 1
                self._frame_slot.put(
                    FrameSnapshot(
                        rgb_frame=rgb,
                        seq_id=self._seq_id,
                        timestamp_ns=time.perf_counter_ns(),
                        width=w,
                        height=h,
                    )
                )

                fps_frames += 1
                elapsed = now_s - fps_window_start
                if elapsed >= 0.5:
                    self._set_fps(fps_frames / elapsed)
                    fps_frames = 0
                    fps_window_start = now_s
        finally:
            if cap is not None:
                cap.release()
            self._set_status(CameraStatus.STOPPED)
            self._set_fps(0.0)
            self._frame_slot.wake()
