"""Doorway in/out tracking for a fridge webcam.

Waits for motion, then keeps watching until a *object-like* frame appears
(detail above the empty-fridge baseline) — so a swinging door alone does not
count as a successful in/out capture.
"""

from __future__ import annotations

import cv2
import numpy as np

PREVIEW_PATH = "/tmp/stockd-preview.jpg"
DEFAULT_MIN_BRIGHTNESS = 18.0


def frame_brightness(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return float(np.mean(gray))


def is_too_dark(frame: np.ndarray, *, min_brightness: float = DEFAULT_MIN_BRIGHTNESS) -> bool:
    return frame_brightness(frame) < min_brightness


def frame_detail(frame: np.ndarray) -> float:
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    return float(np.std(gray))


def frame_interest(frame: np.ndarray, motion_score: float) -> float:
    bright = frame_brightness(frame)
    if bright < DEFAULT_MIN_BRIGHTNESS:
        return -1.0
    return bright * 0.25 + frame_detail(frame) * 1.5 + motion_score * 2.0


def frame_changed(
    previous: np.ndarray | None,
    current: np.ndarray,
    *,
    threshold: float = 4.0,
    min_area_ratio: float = 0.005,
) -> tuple[bool, float]:
    if previous is None:
        return False, 0.0

    prev = cv2.cvtColor(previous, cv2.COLOR_BGR2GRAY) if previous.ndim == 3 else previous
    cur = cv2.cvtColor(current, cv2.COLOR_BGR2GRAY) if current.ndim == 3 else current
    if prev.shape != cur.shape:
        cur = cv2.resize(cur, (prev.shape[1], prev.shape[0]))

    prev = cv2.GaussianBlur(prev, (5, 5), 0)
    cur = cv2.GaussianBlur(cur, (5, 5), 0)

    diff = cv2.absdiff(prev, cur)
    score = float(np.mean(diff))
    hot = float(np.mean(diff > threshold))
    changed = score >= threshold or hot >= min_area_ratio
    return changed, score


def wait_for_motion(
    grab_bgr,
    *,
    settle_frames: int = 10,
    poll_delay_s: float = 0.04,
    threshold: float = 3.5,
    min_area_ratio: float = 0.004,
    cooldown_s: float = 0.35,
    max_wait_s: float | None = 180.0,
    track_window_s: float = 5.0,
    quiet_frames_to_end: int = 4,
    buffer_size: int = 20,
    object_detail_margin: float = 6.0,
    preview: bool = False,
    verbose: bool = False,
    min_brightness: float = DEFAULT_MIN_BRIGHTNESS,
) -> np.ndarray:
    """Capture the best doorway in/out frame.

    1) Measure empty-fridge baseline detail
    2) Wait for lit motion (door / hand)
    3) Keep collecting until a frame is clearly "busier" than empty (item in view)
       or the track window ends with the best candidate
    """
    import time
    from collections import deque

    use_gui = False
    if preview:
        print(f"Live preview: {PREVIEW_PATH}", flush=True)
        try:
            probe = grab_bgr()
            cv2.imshow("Stockd in/out", probe)
            cv2.waitKey(1)
            use_gui = True
        except cv2.error:
            use_gui = False

    prev = None
    baseline_details: list[float] = []
    recent: deque[tuple[float, float, np.ndarray]] = deque(maxlen=buffer_size)
    # recent entries: (interest, detail, frame)

    print("Calibrating empty doorway view — hold still for a moment…", flush=True)
    for _ in range(settle_frames):
        prev = grab_bgr()
        if not is_too_dark(prev, min_brightness=min_brightness):
            d = frame_detail(prev)
            baseline_details.append(d)
            recent.append((frame_interest(prev, 0.0), d, prev.copy()))
        if preview:
            cv2.imwrite(PREVIEW_PATH, prev)
            if use_gui:
                try:
                    cv2.imshow("Stockd in/out", prev)
                    cv2.waitKey(1)
                except cv2.error:
                    use_gui = False
        time.sleep(poll_delay_s)

    baseline = float(np.median(baseline_details)) if baseline_details else 20.0
    object_detail_min = baseline + object_detail_margin
    print(
        f"Ready. Empty-detail≈{baseline:.1f}; need item-detail≥{object_detail_min:.1f}. "
        "Pass food through the camera view.",
        flush=True,
    )

    started = time.monotonic()
    tracking = False
    track_started = 0.0
    quiet_streak = 0
    saw_object = False
    best_frame: np.ndarray | None = None
    best_score = -1.0
    best_detail = -1.0
    force_snap = False

    def _consider(frame: np.ndarray, motion_score: float) -> None:
        nonlocal best_frame, best_score, best_detail, saw_object
        if is_too_dark(frame, min_brightness=min_brightness):
            return
        detail = frame_detail(frame)
        interest = frame_interest(frame, motion_score)
        recent.append((interest, detail, frame.copy()))
        if detail >= object_detail_min:
            saw_object = True
        if interest >= best_score and detail >= max(baseline * 0.9, best_detail * 0.5):
            # Prefer frames that look more like an object than empty shelf.
            if detail >= best_detail or interest > best_score + 5:
                best_score = interest
                best_detail = detail
                best_frame = frame.copy()

    def _pick() -> tuple[np.ndarray | None, float, float]:
        picked = best_frame
        p_score = best_score
        p_detail = best_detail
        for interest, detail, fr in recent:
            if detail < object_detail_min and saw_object:
                continue
            if interest > p_score or (picked is None and detail >= object_detail_min):
                picked, p_score, p_detail = fr, interest, detail
        # If we never beat empty baseline, still return busiest recent lit frame.
        if picked is None:
            for interest, detail, fr in recent:
                if interest > p_score:
                    picked, p_score, p_detail = fr, interest, detail
        return picked, p_score, p_detail

    try:
        while True:
            if max_wait_s is not None and (time.monotonic() - started) > max_wait_s:
                raise TimeoutError("No doorway in/out detected before max_wait_s")

            frame = grab_bgr()
            bright = frame_brightness(frame)
            dark = bright < min_brightness
            changed, motion_score = frame_changed(
                prev, frame, threshold=threshold, min_area_ratio=min_area_ratio
            )
            detail = 0.0 if dark else frame_detail(frame)
            is_object = (not dark) and detail >= object_detail_min

            if not dark:
                _consider(frame, motion_score)

            if verbose:
                print(
                    f"m={motion_score:.1f} L={bright:.0f} d={detail:.1f} "
                    f"obj={is_object} track={tracking} saw={saw_object}",
                    flush=True,
                )

            if preview:
                shown = frame.copy()
                state = "DARK" if dark else ("ITEM" if is_object else ("TRACK" if tracking else "wait"))
                cv2.putText(
                    shown,
                    f"{state} m={motion_score:.1f} d={detail:.0f}/{object_detail_min:.0f}",
                    (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 0, 255) if dark else ((0, 255, 0) if is_object else (0, 200, 255)),
                    2,
                    cv2.LINE_AA,
                )
                cv2.imwrite(PREVIEW_PATH, shown)
                if use_gui:
                    try:
                        cv2.imshow("Stockd in/out", shown)
                        if (cv2.waitKey(1) & 0xFF) in (27, ord("q")):
                            force_snap = True
                    except cv2.error:
                        use_gui = False

            if force_snap and not dark:
                best_frame = frame.copy()
                best_score = frame_interest(frame, motion_score)
                best_detail = detail
                saw_object = True
                break

            if changed and not dark and not tracking:
                tracking = True
                track_started = time.monotonic()
                quiet_streak = 0
                print("Motion — waiting for item in doorway…", flush=True)

            if tracking:
                if is_object:
                    quiet_streak = 0
                elif changed:
                    quiet_streak = 0
                else:
                    quiet_streak += 1

                elapsed = time.monotonic() - track_started
                # Finish only after we've seen an object-like frame, then a brief quiet,
                # OR after the full window (take best effort).
                can_finish = saw_object and elapsed >= cooldown_s and quiet_streak >= quiet_frames_to_end
                timed_out = elapsed >= track_window_s
                if can_finish or (timed_out and (saw_object or best_frame is not None)):
                    picked, p_score, p_detail = _pick()
                    if picked is None or is_too_dark(picked, min_brightness=min_brightness):
                        print("No usable item frame — try again, pass food through the view.", flush=True)
                        tracking = False
                        saw_object = False
                        best_frame = None
                        best_score = -1.0
                        best_detail = -1.0
                        prev = frame
                        time.sleep(poll_delay_s)
                        continue
                    if not saw_object:
                        print(
                            "Warning: only door/empty motion seen — recognition may be weak. "
                            "Hold the item in the camera view next time.",
                            flush=True,
                        )
                    best_frame, best_score, best_detail = picked, p_score, p_detail
                    break
                if timed_out and not saw_object:
                    print(
                        "Door moved but no item detail spike — still watching. "
                        "Hold can/food in front of the lens.",
                        flush=True,
                    )
                    # Extend one more window instead of giving up on empty door swing.
                    track_started = time.monotonic()
                    quiet_streak = 0

            prev = frame
            time.sleep(poll_delay_s)

        assert best_frame is not None
        cv2.imwrite("/tmp/stockd-last.jpg", best_frame)
        if preview:
            cv2.imwrite(PREVIEW_PATH, best_frame)
            if use_gui:
                try:
                    cv2.imshow("Stockd in/out", best_frame)
                    cv2.waitKey(300)
                except cv2.error:
                    pass
        print(
            f"Captured in/out frame (detail={best_detail:.1f}, interest={best_score:.1f}).",
            flush=True,
        )
        return best_frame
    finally:
        if use_gui:
            try:
                cv2.destroyAllWindows()
            except cv2.error:
                pass
