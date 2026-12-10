#!/usr/bin/env python3
"""Pi 3–friendly IN/OUT tracker (no YOLO / no torch).

Hold-to-scan (wall-clock, works on choppy video):
  - Hold item in the TOP half    ~2s → scan → IN  (into fridge)
  - Hold item in the BOTTOM half ~2s → scan → OUT (out of fridge)

Brief tracking gaps are tolerated so Pi choppiness doesn't reset the hold.

Examples:
  python opencv_inout.py --camera 0 --show
  python opencv_inout.py --camera 0 --show --hold-seconds 2
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np

DEFAULT_API = "https://stockd.masonlui.com"

BLOCKED_NAME_PARTS = (
    "face",
    "person",
    "people",
    "human",
    "man",
    "woman",
    "boy",
    "girl",
    "child",
    "selfie",
    "portrait",
    "head",
    "hand",
    "arm",
    "body",
)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Stockd OpenCV hold-to-scan in/out (Pi 3)")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--show", action="store_true")
    p.add_argument("--width", type=int, default=320)
    p.add_argument("--height", type=int, default=240)
    p.add_argument(
        "--min-blob",
        type=float,
        default=0.003,
        help="Min blob area as fraction of frame (food-sized)",
    )
    p.add_argument(
        "--max-blob",
        type=float,
        default=0.22,
        help="Max blob area fraction — close-up food OK; huge arms/hoodie ignored",
    )
    p.add_argument(
        "--hold-seconds",
        type=float,
        default=0.5,
        help="Seconds to hold still in a half before scan + IN/OUT (default 0.5)",
    )
    p.add_argument(
        "--gap-seconds",
        type=float,
        default=0.6,
        help="Allow this many seconds of lost tracking without resetting the hold",
    )
    p.add_argument(
        "--gone-frames",
        type=int,
        default=18,
        help="Frames without a blob before fully resetting for the next item",
    )
    p.add_argument(
        "--flip-dir",
        action="store_true",
        help="Swap IN/OUT (top→OUT, bottom→IN)",
    )
    p.add_argument("--api", default=DEFAULT_API)
    p.add_argument(
        "--email",
        default=os.environ.get("STOCKD_EMAIL", ""),
        help="Stockd account email (or set STOCKD_EMAIL; prompted if omitted)",
    )
    p.add_argument(
        "--password",
        default=os.environ.get("STOCKD_PASSWORD", ""),
        help="Stockd account password (or set STOCKD_PASSWORD; prompted if omitted)",
    )
    p.add_argument("--no-sync", action="store_true")
    p.add_argument(
        "--identify",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Name the item via Stockd/OpenAI when hold completes (default on)",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def _ema(prev: float | None, value: float, alpha: float = 0.35) -> float:
    if prev is None:
        return value
    return alpha * value + (1.0 - alpha) * prev


def is_blocked_name(name: str) -> bool:
    n = name.strip().lower()
    if not n:
        return True
    return any(part in n for part in BLOCKED_NAME_PARTS)


def _skin_ratio(crop: np.ndarray) -> float:
    if crop.size == 0:
        return 0.0
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    total = float(crop.shape[0] * crop.shape[1]) or 1.0
    m1 = cv2.inRange(hsv, (0, 25, 50), (25, 180, 255))
    m2 = cv2.inRange(hsv, (160, 25, 50), (180, 180, 255))
    return (cv2.countNonZero(m1) + cv2.countNonZero(m2)) / total


def _hsv_hist(crop: np.ndarray) -> np.ndarray | None:
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [24, 32], [0, 180, 0, 256])
    cv2.normalize(hist, hist, 0, 1, cv2.NORM_MINMAX)
    return hist


def _hist_score(a: np.ndarray | None, b: np.ndarray | None) -> float:
    if a is None or b is None:
        return 0.0
    return float(cv2.compareHist(a, b, cv2.HISTCMP_CORREL))


def _item_score(
    frame: np.ndarray,
    box: tuple[int, int, int, int],
    area: float,
    frame_area: float,
    lock_hist: np.ndarray | None = None,
) -> float | None:
    x, y, bw, bh = box
    h, w = frame.shape[:2]
    if bh > 0.70 * h and bw > 0.45 * w:
        return None
    aspect = max(bw, bh) / max(1.0, float(min(bw, bh)))
    if aspect > 3.0:
        return None

    crop = frame[y : y + max(1, bh), x : x + max(1, bw)]
    if crop.size == 0:
        return None
    skin = _skin_ratio(crop)
    if skin > 0.45:
        return None

    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    sat = float(np.mean(hsv[:, :, 1]))
    val = float(np.mean(hsv[:, :, 2]))
    if sat < 18 and val < 70:
        return None

    fill = area / max(1.0, float(bw * bh))
    if fill < 0.15:
        return None

    frac = area / max(1.0, frame_area)
    size_score = 1.0 - abs(frac - 0.06) / 0.14
    size_score = max(0.0, min(1.0, size_score))
    compact = 1.0 / aspect
    color = min(1.0, sat / 70.0)
    skin_pen = 1.0 - skin
    fill_score = min(1.0, fill / 0.45)

    score = (
        0.28 * size_score
        + 0.22 * compact
        + 0.20 * color
        + 0.16 * skin_pen
        + 0.14 * fill_score
    )
    if lock_hist is not None:
        hist = _hsv_hist(crop)
        corr = _hist_score(lock_hist, hist)
        if corr >= 0.25:
            score += 0.30 * corr
        else:
            score *= 0.55
    return score


def best_item_blob(
    frame: np.ndarray,
    fgbg,
    *,
    min_blob_frac: float,
    max_blob_frac: float,
    lock_hist: np.ndarray | None = None,
) -> tuple[int, int, int, int, float] | None:
    fg = fgbg.apply(frame)
    fg = cv2.medianBlur(fg, 5)
    _, fg = cv2.threshold(fg, 200, 255, cv2.THRESH_BINARY)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, kernel, iterations=2)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, kernel, iterations=2)

    contours, _ = cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None

    h, w = frame.shape[:2]
    frame_area = float(h * w)
    min_area = frame_area * min_blob_frac
    max_area = frame_area * max_blob_frac
    best = None
    best_score = -1.0
    for c in contours:
        area = float(cv2.contourArea(c))
        if area < min_area or area > max_area:
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        score = _item_score(frame, (x, y, bw, bh), area, frame_area, lock_hist)
        if score is None or score <= best_score:
            continue
        best = (x, y, bw, bh, area)
        best_score = score
    return best


def half_for_y(cy: float, frame_h: float) -> str:
    return "top" if cy < frame_h * 0.5 else "bottom"


def apply_inventory_delta(api, direction: str, name: str = "Unknown item") -> None:
    from api import StockdApiError

    try:
        items = api.list_inventory()
        match = next(
            (i for i in items if str(i.get("name", "")).strip().lower() == name.lower()),
            None,
        )
        if direction == "IN":
            if match:
                new_qty = float(match.get("quantity") or 0) + 1.0
                updated = api.update_item(str(match["id"]), {"quantity": new_qty})
                print(
                    f"  → App IN  {name}: qty {match.get('quantity')} → {updated.get('quantity')}"
                )
            else:
                created = api.create_item(
                    {
                        "name": name,
                        "quantity": 1,
                        "unit": "each",
                        "category": "other",
                        "location": "fridge",
                    }
                )
                print(f"  → App IN  {name}: created qty={created.get('quantity')}")
            return

        if not match:
            print(f"  → App OUT {name}: nothing in inventory to remove")
            return
        new_qty = float(match.get("quantity") or 0) - 1.0
        if new_qty <= 0:
            api.delete_item(str(match["id"]))
            print(f"  → App OUT {name}: removed (qty was {match.get('quantity')})")
        else:
            updated = api.update_item(str(match["id"]), {"quantity": new_qty})
            print(
                f"  → App OUT {name}: qty {match.get('quantity')} → {updated.get('quantity')}"
            )
    except StockdApiError as exc:
        print(f"  Stockd error: {exc}", file=sys.stderr)


def _crop_box(
    frame: np.ndarray,
    box: tuple[int, int, int, int, float],
    *,
    pad_frac: float = 0.25,
) -> np.ndarray:
    x, y, w, h, _area = box
    pad = int(pad_frac * max(w, h))
    H, W = frame.shape[:2]
    x1 = max(0, x - pad)
    y1 = max(0, y - pad)
    x2 = min(W, x + w + pad)
    y2 = min(H, y + h + pad)
    if x2 <= x1 or y2 <= y1:
        return frame
    return frame[y1:y2, x1:x2]


def _upscale_for_label(img: np.ndarray, *, min_side: int = 640) -> np.ndarray:
    if img is None or img.size == 0:
        return img
    h, w = img.shape[:2]
    side = min(h, w)
    if side >= min_side:
        return img
    scale = min_side / float(side)
    return cv2.resize(
        img,
        (max(1, int(w * scale)), max(1, int(h * scale))),
        interpolation=cv2.INTER_CUBIC,
    )


def local_food_guess(crop: np.ndarray, *, verbose: bool = False) -> str | None:
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    total = float(crop.shape[0] * crop.shape[1]) or 1.0

    yellow = cv2.inRange(hsv, (18, 90, 90), (38, 255, 255))
    y_ratio = cv2.countNonZero(yellow) / total
    if verbose:
        print(f"  color yellow_ratio={y_ratio:.2f}")
    if y_ratio > 0.28:
        return "Banana"

    orange = cv2.inRange(hsv, (6, 100, 80), (18, 255, 255))
    if cv2.countNonZero(orange) / total > 0.28:
        return "Orange"

    red1 = cv2.inRange(hsv, (0, 90, 60), (8, 255, 255))
    red2 = cv2.inRange(hsv, (165, 90, 60), (180, 255, 255))
    if (cv2.countNonZero(red1) + cv2.countNonZero(red2)) / total > 0.25:
        return "Apple"

    return None


def _names_from_analysis(analysis: dict) -> list[str]:
    dets = analysis.get("detections") or []
    names: list[str] = []
    for d in dets:
        name = str(d.get("name") or "").strip()
        if not name or is_blocked_name(name):
            if name:
                print(f"  vision ignored non-food label: {name}")
            continue
        names.append(name)
    adds = [
        str(d.get("name") or "").strip()
        for d in dets
        if d.get("role", "add") == "add"
        and str(d.get("name") or "").strip()
        and not is_blocked_name(str(d.get("name") or ""))
    ]
    return adds or names


def identify_item(
    api,
    frame: np.ndarray,
    box: tuple[int, int, int, int, float] | None = None,
) -> str:
    from api import StockdApiError

    crop = _crop_box(frame, box, pad_frac=0.2) if box is not None else frame
    crop = _upscale_for_label(crop)
    candidates = [("crop", crop), ("full", frame)]

    for label, img in candidates:
        if img is None or getattr(img, "size", 0) == 0:
            continue
        if label == "crop" and _skin_ratio(img) > 0.55:
            print("  vision[crop]: skipped (looks like hand/skin)")
            continue
        ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 97])
        if not ok:
            continue
        Path(f"/tmp/stockd-identify-{label}.jpg").write_bytes(bytes(buf))
        try:
            analysis = api.analyze_image_bytes(bytes(buf), filename=f"{label}.jpg")
            dets = analysis.get("detections") or []
            print(
                f"  vision[{label}]: provider={analysis.get('provider')} "
                f"mock={analysis.get('mock')} dets={len(dets)} "
                f"names={[d.get('name') for d in dets[:5]]}"
            )
            if analysis.get("message"):
                print(f"  vision msg: {analysis.get('message')}")
            if analysis.get("mock"):
                print("  warning: vision is MOCK — deploy backend with real OpenAI for labels")
            names = _names_from_analysis(analysis)
            if names:
                return names[0]
        except (StockdApiError, Exception) as exc:
            print(f"  identify[{label}] failed: {exc}", file=sys.stderr)

    guess = local_food_guess(crop, verbose=True)
    if guess:
        print(f"  local color guess: {guess}")
        return guess

    print("  vision: no food name")
    return ""


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"Cannot open camera {args.camera}", file=sys.stderr)
        return 1
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)

    sync = bool(args.api) and not args.no_sync
    print(f"Camera {args.camera}  OpenCV hold-to-scan (Pi 3 OK — no YOLO)")
    if args.flip_dir:
        print(f"  Hold TOP ~{args.hold_seconds:g}s    → OUT + scan")
        print(f"  Hold BOTTOM ~{args.hold_seconds:g}s → IN  + scan  [--flip-dir]")
    else:
        print(f"  Hold TOP ~{args.hold_seconds:g}s    → IN  + scan (into fridge)")
        print(f"  Hold BOTTOM ~{args.hold_seconds:g}s → OUT + scan (out of fridge)")
    print("  Uses real seconds (not frame count) so choppy video is OK.")
    print("  Keep the item in that half until the countdown finishes.")
    print("Press q to quit.")

    stockd = None
    if sync:
        from api import StockdApiError, StockdClient

        email = args.email.strip() or input("Stockd email: ").strip()
        password = args.password or getpass.getpass("Stockd password: ")
        stockd = StockdClient(args.api, timeout=90.0)
        try:
            stockd.login(email, password)
            n = len(stockd.list_inventory())
            print(f"Stockd sync ON → {args.api}  ({email}, {n} items)")
        except StockdApiError as exc:
            print(f"Stockd login failed: {exc}", file=sys.stderr)
            stockd.close()
            cap.release()
            return 1
    else:
        print("Stockd sync OFF")

    if args.identify:
        print("Identify ON — scans when the hold completes")
    else:
        print("Identify OFF")

    fgbg = cv2.createBackgroundSubtractorMOG2(
        history=120, varThreshold=32, detectShadows=False
    )
    for _ in range(25):
        ok, frame = cap.read()
        if ok and frame is not None:
            fgbg.apply(frame, learningRate=0.1)
        time.sleep(0.03)

    missing = 0
    fired = False
    last_direction: str | None = None
    pending_name = ""
    best_area_this_visit = 0.0
    best_frame_this_visit = None
    best_box_this_visit = None
    in_count = 0
    out_count = 0
    ema_cx: float | None = None
    ema_cy: float | None = None
    lock_hist: np.ndarray | None = None
    hold_half: str | None = None
    hold_started: float | None = None
    last_seen_t: float | None = None
    frames = 0
    last_box = None
    last_frame = None
    do_identify = bool(args.identify)

    def reset_visit() -> None:
        nonlocal fired, last_direction, pending_name
        nonlocal best_area_this_visit, best_frame_this_visit, best_box_this_visit
        nonlocal ema_cx, ema_cy, lock_hist, hold_half, hold_started, last_seen_t, last_box
        fired = False
        last_direction = None
        pending_name = ""
        best_area_this_visit = 0.0
        best_frame_this_visit = None
        best_box_this_visit = None
        ema_cx = None
        ema_cy = None
        lock_hist = None
        hold_half = None
        hold_started = None
        last_seen_t = None
        last_box = None

    def snapshot_and_label(frame_for_id: np.ndarray, box_for_id) -> str:
        nonlocal pending_name
        crop = _crop_box(frame_for_id, box_for_id) if box_for_id is not None else frame_for_id
        crop_up = _upscale_for_label(crop)
        ok_full, buf_full = cv2.imencode(
            ".jpg", frame_for_id, [int(cv2.IMWRITE_JPEG_QUALITY), 95]
        )
        ok_crop, buf_crop = cv2.imencode(
            ".jpg", crop_up, [int(cv2.IMWRITE_JPEG_QUALITY), 97]
        )
        if ok_full:
            Path("/tmp/stockd-item-snapshot.jpg").write_bytes(bytes(buf_full))
        if ok_crop:
            Path("/tmp/stockd-item-crop.jpg").write_bytes(bytes(buf_crop))
        print("  snapshot saved → /tmp/stockd-item-crop.jpg")

        if not do_identify:
            return pending_name

        if stockd is not None:
            print("  identifying snapshot with OpenAI (via Stockd)…")
            name = identify_item(stockd, frame_for_id, box_for_id)
            if name and not is_blocked_name(name):
                pending_name = name
                print(f"  labeled (OpenAI): {pending_name}")
                return pending_name
            guess = local_food_guess(crop, verbose=args.verbose)
            if guess:
                pending_name = guess
                print(f"  labeled (color fallback): {pending_name}")
            else:
                print("  could not label item")
        else:
            guess = local_food_guess(crop, verbose=args.verbose)
            if guess:
                pending_name = guess
                print(f"  labeled (color): {pending_name}")
        return pending_name

    def label_and_emit(direction: str, reason: str) -> None:
        nonlocal fired, last_direction, pending_name, in_count, out_count
        fired = True
        last_direction = direction

        frame_for_id = best_frame_this_visit if best_frame_this_visit is not None else last_frame
        box_for_id = best_box_this_visit or last_box
        if frame_for_id is not None:
            snapshot_and_label(frame_for_id, box_for_id)

        if direction == "IN":
            in_count += 1
        else:
            out_count += 1
        label = pending_name or "(unlabeled)"
        print(
            f"{direction:3} {label}  ({reason})  "
            f"totals in={in_count} out={out_count}"
        )
        if stockd is not None and pending_name:
            apply_inventory_delta(stockd, direction, pending_name)
        elif stockd is not None:
            print("  skipped inventory write (no food name)")

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            last_frame = frame
            frames += 1
            now = time.monotonic()
            frame_h = float(frame.shape[0])
            mid_y = int(frame_h * 0.5)

            blob = best_item_blob(
                frame,
                fgbg,
                min_blob_frac=args.min_blob,
                max_blob_frac=args.max_blob,
                lock_hist=lock_hist,
            )
            annotated = frame.copy()
            cv2.line(annotated, (0, mid_y), (annotated.shape[1], mid_y), (220, 220, 80), 2)
            cv2.putText(
                annotated,
                f"TOP hold {args.hold_seconds:g}s = IN",
                (8, max(18, mid_y - 8)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (80, 200, 80),
                1,
            )
            cv2.putText(
                annotated,
                f"BOTTOM hold {args.hold_seconds:g}s = OUT",
                (8, min(annotated.shape[0] - 8, mid_y + 18)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (80, 160, 255),
                1,
            )
            status = "waiting — show item"

            if blob is not None:
                x, y, w, h, area = blob
                last_box = (x, y, w, h, area)
                missing = 0
                last_seen_t = now
                cx = x + w / 2.0
                cy = y + h / 2.0
                ema_cx = _ema(ema_cx, cx)
                ema_cy = _ema(ema_cy, cy)
                assert ema_cx is not None and ema_cy is not None

                if area >= best_area_this_visit:
                    best_area_this_visit = area
                    best_frame_this_visit = frame.copy()
                    best_box_this_visit = last_box

                if lock_hist is None:
                    lock_hist = _hsv_hist(frame[y : y + h, x : x + w])
                    if lock_hist is not None and args.verbose:
                        print("  locked onto item appearance")

                half = half_for_y(ema_cy, frame_h)

                if fired and last_direction:
                    status = f"DONE {last_direction} {pending_name or ''}".strip()
                else:
                    if hold_half != half:
                        hold_half = half
                        hold_started = now
                        print(f"  hold started in {half} — keep still ~{args.hold_seconds:g}s")
                    assert hold_started is not None
                    held = now - hold_started
                    status = f"HOLD {half} {held:.1f}/{args.hold_seconds:g}s"
                    if pending_name:
                        status += f" [{pending_name}]"

                    if held >= args.hold_seconds:
                        going_in = half == "top"
                        if args.flip_dir:
                            going_in = not going_in
                        direction = "IN" if going_in else "OUT"
                        label_and_emit(direction, f"hold_{half}_{args.hold_seconds:g}s")

                color = (0, 255, 0) if "IN" in status else (0, 165, 255)
                if status.startswith(("waiting", "HOLD")):
                    color = (0, 255, 255)
                cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
                cv2.circle(annotated, (int(ema_cx), int(ema_cy)), 5, color, -1)
                cv2.putText(
                    annotated,
                    f"{status} area={area:.0f}",
                    (x, max(20, y - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    color,
                    2,
                )
            else:
                missing += 1
                # Tolerate short gaps while holding (choppy Pi)
                if (
                    not fired
                    and hold_started is not None
                    and last_seen_t is not None
                    and (now - last_seen_t) <= args.gap_seconds
                ):
                    held = now - hold_started
                    status = f"HOLD {hold_half} {held:.1f}/{args.hold_seconds:g}s (gap…)"
                    if last_box is not None:
                        x, y, w, h, area = last_box
                        cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 255), 1)
                elif missing >= args.gone_frames:
                    if hold_started is not None and not fired:
                        print("  hold canceled (item left view)")
                    reset_visit()
                elif last_box is not None:
                    x, y, w, h, area = last_box
                    cv2.rectangle(annotated, (x, y), (x + w, y + h), (0, 255, 255), 1)
                    status = "coasting…"
                    if pending_name:
                        status += f" [{pending_name}]"

            if args.verbose and frames % 15 == 0:
                print(
                    f"… fired={fired} half={hold_half} "
                    f"hold={0 if hold_started is None else now - hold_started:.1f}s "
                    f"name={pending_name!r}"
                )

            if args.show:
                try:
                    cv2.putText(
                        annotated,
                        f"IN={in_count} OUT={out_count}  {pending_name or '…'}  {status}   q=quit",
                        (8, 20),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (220, 220, 220),
                        1,
                    )
                    cv2.imshow("Stockd hold-to-scan (Pi 3)", annotated)
                    if (cv2.waitKey(1) & 0xFF) == ord("q"):
                        break
                except cv2.error:
                    cv2.imwrite("/tmp/stockd-opencv-inout.jpg", annotated)
                    args.show = False
                    print("No GUI — writing /tmp/stockd-opencv-inout.jpg")

    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        if stockd is not None:
            stockd.close()
        cap.release()
        try:
            cv2.destroyAllWindows()
        except cv2.error:
            pass
        if last_frame is not None:
            cv2.imwrite("/tmp/stockd-opencv-inout.jpg", last_frame)

    print(json.dumps({"in_count": in_count, "out_count": out_count}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
