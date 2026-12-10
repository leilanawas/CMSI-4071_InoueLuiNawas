#!/usr/bin/env python3
"""YOLO in/out for Stockd — direction from box size.

Primary signal while tracked:
  - box gets BIGGER  → IN
  - box gets SMALLER → OUT

After a short HOLD, instant mode fires once when that size change is clear.

Use --flip-dir if IN/OUT feel reversed for your cam.

Examples:
  python yolo_inout.py --camera 0 --show
  python yolo_inout.py --camera 0 --show --flip-dir
  python yolo_inout.py --camera 0 --show --no-sync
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


# COCO has only these food + beverage classes (ids are fixed in yolov8n.pt).
# Cans/jars usually show up as "bottle". No milk carton, tupperware, eggs, etc.
COCO_FOOD_AND_DRINK = {
    # beverages / drinkware
    39: "bottle",
    40: "wine glass",
    41: "cup",
    # food
    45: "bowl",
    46: "banana",
    47: "apple",
    48: "sandwich",
    49: "orange",
    50: "broccoli",
    51: "carrot",
    52: "hot dog",
    53: "pizza",
    54: "donut",
    55: "cake",
}

CATEGORY_FOR_CLASS = {
    "bottle": "beverages",
    "wine glass": "other",
    "cup": "other",
    "bowl": "other",
    "banana": "produce",
    "apple": "produce",
    "sandwich": "leftovers",
    "orange": "produce",
    "broccoli": "produce",
    "carrot": "produce",
    "hot dog": "meat",
    "pizza": "leftovers",
    "donut": "other",
    "cake": "other",
    "tupperware": "leftovers",
    "can": "other",
}

DEFAULT_API = "https://stockd.masonlui.com"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Stockd YOLO in/out (motion direction)")
    p.add_argument("--camera", type=int, default=0)
    p.add_argument("--model", default="yolov8n.pt")
    p.add_argument(
        "--all-classes",
        action="store_true",
        help="Include non-food COCO classes (person, chair, …). Default: food + beverages only",
    )
    p.add_argument(
        "--conf",
        type=float,
        default=0.15,
        help="Detection confidence (default 0.15; lower while locked so motion doesn't drop the box)",
    )
    p.add_argument("--imgsz", type=int, default=960)
    p.add_argument(
        "--min-frames",
        type=int,
        default=6,
        help="Must see object this many frames before leave counts",
    )
    p.add_argument(
        "--gone-frames",
        type=int,
        default=22,
        help="Frames without the object before leave (bridges flicker)",
    )
    p.add_argument(
        "--min-travel",
        type=float,
        default=50.0,
        help="Optional vertical assist threshold (depth/size is primary)",
    )
    p.add_argument(
        "--min-area-ratio",
        type=float,
        default=1.18,
        help="Size change: bigger = IN, smaller = OUT",
    )
    p.add_argument(
        "--lock-frames",
        type=int,
        default=2,
        help="Same class frames before lock (path still builds immediately)",
    )
    p.add_argument(
        "--instant",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Fire IN/OUT as soon as up/down is clear after a short hold (default: on)",
    )
    p.add_argument(
        "--settle-frames",
        type=int,
        default=10,
        help="Hold still this many frames before motion counts (stops false OUT when entering frame)",
    )
    p.add_argument(
        "--flip-dir",
        action="store_true",
        help="Swap IN/OUT (if down-the-frame is actually taking food out)",
    )
    p.add_argument(
        "--multi",
        action="store_true",
        help="Track every food class at once (default: only the strongest box — more consistent)",
    )
    p.add_argument(
        "--no-track",
        action="store_true",
        help="Disable Ultralytics ByteTrack (on by default for steadier IDs)",
    )
    p.add_argument("--show", action="store_true")
    p.add_argument(
        "--api",
        default=DEFAULT_API,
        help=f"Stockd API base URL (default: {DEFAULT_API}). Empty string disables sync.",
    )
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
    p.add_argument(
        "--confirm",
        action="store_true",
        default=True,
        help="Write Stockd inventory on IN/OUT (default: on)",
    )
    p.add_argument(
        "--no-sync",
        action="store_true",
        help="Detect only — do not write inventory",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def display_name(yolo_class: str) -> str:
    return yolo_class.replace("_", " ").strip().title() or "Unknown"


def apply_inventory_delta(
    *,
    api,
    direction: str,
    yolo_class: str,
    frame,
) -> None:
    from api import StockdApiError

    ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
    if ok:
        Path("/tmp/stockd-yolo-last.jpg").write_bytes(bytes(buf))

    name = display_name(yolo_class)
    category = CATEGORY_FOR_CLASS.get(yolo_class.lower(), "other")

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
                        "category": category,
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


class MotionDirectionTracker:
    """IN/OUT from smoothed path — away from you = IN, toward you = OUT."""

    def __init__(
        self,
        *,
        min_frames: int = 6,
        gone_frames: int = 22,
        min_travel: float = 50.0,
        min_area_ratio: float = 1.18,
        flip_dir: bool = False,
        smooth: float = 0.28,
        single: bool = True,
        lock_frames: int = 2,
        instant: bool = True,
        settle_frames: int = 10,
    ) -> None:
        self.min_frames = min_frames
        self.gone_frames = gone_frames
        self.min_travel = min_travel
        self.min_area_ratio = min_area_ratio
        self.flip_dir = flip_dir
        self.smooth = smooth
        self.single = single
        self.lock_frames = lock_frames
        self.instant = instant
        self.settle_frames = settle_frames
        self._visible: dict[str, int] = {}
        self._missing: dict[str, int] = {}
        self._path: dict[str, list[tuple[float, float, float]]] = {}
        self._ema: dict[str, tuple[float, float, float]] = {}
        self._lock: str | None = None
        self._candidate: str | None = None
        self._candidate_hits: int = 0
        self._fired: dict[str, str] = {}  # name → IN|OUT already counted this visit
        self._settled: dict[str, bool] = {}
        self._baseline: dict[str, tuple[float, float, float]] = {}
        self._qty: dict[str, int] = {}
        self.in_count = 0
        self.out_count = 0

    def _slope_y(self, path: list[tuple[float, float, float]]) -> float:
        """Total y change from least-squares fit (stable vs noisy start/end)."""
        n = len(path)
        if n < 2:
            return 0.0
        xs = list(range(n))
        ys = [p[1] for p in path]
        mean_x = (n - 1) / 2.0
        mean_y = sum(ys) / n
        num = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
        den = sum((x - mean_x) ** 2 for x in xs) or 1.0
        return (num / den) * (n - 1)

    def _area_ratio(self, path: list[tuple[float, float, float]]) -> float:
        n = max(2, min(6, len(path) // 3 or 2))
        sa = sum(p[2] for p in path[:n]) / n
        ea = sum(p[2] for p in path[-n:]) / n
        if sa <= 1:
            return 1.0
        return ea / sa

    def _signals(self, path: list[tuple[float, float, float]]) -> tuple[float, float]:
        return self._slope_y(path), self._area_ratio(path)

    def _decide(self, path: list[tuple[float, float, float]]) -> tuple[str, str]:
        """Return (IN|OUT|SKIP, reason). Bigger=IN, smaller=OUT."""
        if len(path) < self.min_frames:
            return ("SKIP", f"too_short({len(path)}/{self.min_frames})")

        dy, ratio = self._signals(path)
        grow = ratio >= self.min_area_ratio
        shrink = ratio <= 1.0 / self.min_area_ratio

        if grow:
            going_in = True
            reason = f"bigger={ratio:.2f}"
        elif shrink:
            going_in = False
            reason = f"smaller={ratio:.2f}"
        elif abs(dy) >= self.min_travel:
            going_in = dy > 0
            reason = f"dy={dy:+.0f}"
        else:
            return ("SKIP", f"ambiguous size a={ratio:.2f}")

        if self.flip_dir:
            going_in = not going_in
        return ("IN" if going_in else "OUT", reason)

    def live_hint(self, name: str) -> str:
        if name in self._fired:
            return f"DONE {self._fired[name]}"
        path = self._path.get(name) or []
        if not path:
            return "tracking…"
        if not self._settled.get(name):
            n = len(path)
            return f"HOLD still… {n}/{self.settle_frames}"
        base = self._baseline.get(name)
        if not base:
            return "ready — move"
        area_ratio = path[-1][2] / base[2] if base[2] > 1 else 1.0
        if area_ratio >= self.min_area_ratio:
            hint = "→IN" if not self.flip_dir else "→OUT"
            return f"{hint} bigger={area_ratio:.2f}"
        if area_ratio <= 1.0 / self.min_area_ratio:
            hint = "→OUT" if not self.flip_dir else "→IN"
            return f"{hint} smaller={area_ratio:.2f}"
        return f"ready a={area_ratio:.2f} (bigger=IN smaller=OUT)"

    def _emit(self, direction: str, name: str, reason: str) -> tuple[str, str, str]:
        if direction == "IN":
            self._qty[name] = self._qty.get(name, 0) + 1
            self.in_count += 1
        else:
            self._qty[name] = max(0, self._qty.get(name, 0) - 1)
            self.out_count += 1
        self._fired[name] = direction
        return (direction, name, reason)

    def _try_instant(self, name: str) -> tuple[str, str, str] | None:
        """After HOLD, fire once when bigger/smaller is clear."""
        if not self.instant or name in self._fired:
            return None
        if not self._settled.get(name):
            return None
        path = self._path.get(name) or []
        base = self._baseline.get(name)
        if not path or not base:
            return None

        area_ratio = path[-1][2] / base[2] if base[2] > 1 else 1.0

        if area_ratio >= self.min_area_ratio:
            going_in = True
            reason = f"bigger={area_ratio:.2f} instant"
        elif area_ratio <= 1.0 / self.min_area_ratio:
            going_in = False
            reason = f"smaller={area_ratio:.2f} instant"
        else:
            return None

        if self.flip_dir:
            going_in = not going_in
        return self._emit("IN" if going_in else "OUT", name, reason)

    def _reset_partial_track(self, name: str | None) -> None:
        if not name:
            return
        self._visible.pop(name, None)
        self._missing.pop(name, None)
        self._path.pop(name, None)
        self._ema.pop(name, None)
        self._fired.pop(name, None)
        self._settled.pop(name, None)
        self._baseline.pop(name, None)

    def _filter_present(
        self,
        present: dict[str, tuple[float, float, float, float]],
    ) -> dict[str, tuple[float, float, float]]:
        """Build path immediately; lock only gates class flicker, not path start."""
        if not present:
            return {}

        if self.single and self._lock:
            if self._lock in present:
                cx, cy, area, _conf = present[self._lock]
                return {self._lock: (cx, cy, area)}
            # Keep tracking if YOLO renames it (banana→hot dog) — nearest box to last pose
            ema = self._ema.get(self._lock)
            if ema and present:
                ex, ey, _ea = ema
                nearest_name, nearest = min(
                    present.items(),
                    key=lambda kv: (kv[1][0] - ex) ** 2 + (kv[1][1] - ey) ** 2,
                )
                dist = ((nearest[0] - ex) ** 2 + (nearest[1] - ey) ** 2) ** 0.5
                if dist < 180:
                    return {self._lock: (nearest[0], nearest[1], nearest[2])}
            return {}

        if not self.single:
            return {k: (v[0], v[1], v[2]) for k, v in present.items()}

        best_name, best = max(present.items(), key=lambda kv: kv[1][3])
        if best_name == self._candidate:
            self._candidate_hits += 1
        else:
            # Class flicker before lock — drop the partial path
            if self._candidate and self._candidate != best_name and not self._lock:
                self._reset_partial_track(self._candidate)
            self._candidate = best_name
            self._candidate_hits = 1

        if self._candidate_hits >= self.lock_frames:
            self._lock = best_name

        cx, cy, area, _conf = best
        return {best_name: (cx, cy, area)}

    def on_frame(
        self,
        present_raw: dict[str, tuple[float, float, float, float]],
    ) -> list[tuple[str, str, str]]:
        """present_raw: name → (cx, cy, area, conf). Returns (dir, name, reason)."""
        events: list[tuple[str, str, str]] = []
        present = self._filter_present(present_raw)
        present_names = set(present)
        all_names = set(self._visible) | set(self._missing) | present_names

        for name in all_names:
            if name in present_names:
                cx, cy, area = present[name]
                if name in self._ema:
                    px, py, pa = self._ema[name]
                    a = self.smooth
                    cx = a * cx + (1 - a) * px
                    cy = a * cy + (1 - a) * py
                    area = a * area + (1 - a) * pa
                self._ema[name] = (cx, cy, area)
                self._visible[name] = self._visible.get(name, 0) + 1
                self._missing[name] = 0
                self._path.setdefault(name, []).append((cx, cy, area))

                # First N frames = HOLD (entering frame often looks like UP → false OUT)
                if not self._settled.get(name):
                    if len(self._path[name]) >= self.settle_frames:
                        self._settled[name] = True
                        self._baseline[name] = (cx, cy, area)
                        # Path from ready point only
                        self._path[name] = [(cx, cy, area)]
                else:
                    early = self._try_instant(name)
                    if early is not None:
                        events.append(early)
            else:
                if self._visible.get(name, 0) == 0 and name not in self._path:
                    continue
                self._missing[name] = self._missing.get(name, 0) + 1
                # Coast briefly on last pose so a flicker mid-motion doesn't kill the track
                if (
                    name in self._ema
                    and self._missing[name] <= max(6, self.gone_frames // 3)
                    and name not in self._fired
                ):
                    self._path.setdefault(name, []).append(self._ema[name])
                if self._missing[name] == self.gone_frames:
                    if name not in self._fired:
                        path = self._path.get(name, [])
                        direction, reason = self._decide(path)
                        if direction in {"IN", "OUT"}:
                            events.append(self._emit(direction, name, reason))
                        else:
                            events.append(("SKIP", name, reason))
                    # End visit either way
                    self._visible[name] = 0
                    self._missing[name] = 0
                    self._path.pop(name, None)
                    self._ema.pop(name, None)
                    self._fired.pop(name, None)
                    self._settled.pop(name, None)
                    self._baseline.pop(name, None)
                    if self._lock == name:
                        self._lock = None
                        self._candidate = None
                        self._candidate_hits = 0

        return events


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        from ultralytics import YOLO
    except ImportError:
        print("pip install -r requirements-yolo.txt", file=sys.stderr)
        return 1

    cap = cv2.VideoCapture(args.camera)
    if not cap.isOpened():
        print(f"Cannot open camera index {args.camera}", file=sys.stderr)
        return 1

    sync = bool(args.api) and args.confirm and not args.no_sync

    print(f"Camera {args.camera}  model={args.model}  conf>={args.conf}")
    print("Size mode:")
    if args.flip_dir:
        print("  Bigger box  → OUT")
        print("  Smaller box → IN")
        print("  ( --flip-dir is ON )")
    else:
        print("  Bigger box  → IN")
        print("  Smaller box → OUT")
    print("  1) HOLD until ready  2) move closer/farther")
    print("Press q to quit.")

    model = YOLO(args.model)
    model_name = Path(args.model).name.lower()
    stock = model_name in {"yolov8n.pt", "yolov8s.pt", "yolo11n.pt", "yolo26n.pt"}
    class_filter = None if (args.all_classes or not stock) else list(COCO_FOOD_AND_DRINK.keys())
    if class_filter:
        print(f"Food + beverages only: {sorted(COCO_FOOD_AND_DRINK.values())}")
    elif args.all_classes:
        print("All COCO classes enabled (--all-classes)")

    stockd = None
    if sync:
        from api import StockdApiError, StockdClient

        email = args.email.strip() or input("Stockd email: ").strip()
        password = args.password or getpass.getpass("Stockd password: ")
        stockd = StockdClient(args.api)
        try:
            stockd.login(email, password)
            n = len(stockd.list_inventory())
            print(f"Stockd sync ON → {args.api}  ({email}, {n} items)")
            print("  Open https://stockd.masonlui.com on your phone to watch inventory update.")
        except StockdApiError as exc:
            print(f"Stockd login failed: {exc}", file=sys.stderr)
            stockd.close()
            cap.release()
            return 1
    else:
        print("Stockd sync OFF (pass --api URL, or remove --no-sync)")

    tracker = MotionDirectionTracker(
        min_frames=args.min_frames,
        gone_frames=args.gone_frames,
        min_travel=args.min_travel,
        min_area_ratio=args.min_area_ratio,
        flip_dir=args.flip_dir,
        single=not args.multi,
        lock_frames=args.lock_frames,
        instant=args.instant,
        settle_frames=args.settle_frames,
    )
    use_track = not args.no_track
    if not args.multi:
        print(
            f"Consistency: path starts immediately, lock@{args.lock_frames}, "
            "close-up uses size (pull-away/push-in)"
        )
    if use_track:
        print("Tracking: ByteTrack on")
    frames = 0

    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.05)
                continue

            # While locked, drop conf so fast motion doesn't lose the banana
            conf_now = args.conf
            if tracker._lock:
                conf_now = min(args.conf, 0.08)

            predict_kwargs = dict(
                conf=conf_now,
                classes=class_filter,
                imgsz=args.imgsz,
                verbose=False,
            )
            if use_track:
                try:
                    results = model.track(
                        frame,
                        persist=True,
                        tracker="bytetrack.yaml",
                        **predict_kwargs,
                    )
                except Exception:
                    use_track = False
                    results = model.predict(frame, **predict_kwargs)
            else:
                results = model.predict(frame, **predict_kwargs)

            # name → (cx, cy, area, conf)
            present: dict[str, tuple[float, float, float, float]] = {}
            annotated = frame.copy()
            n_det = 0
            hint_name = ""
            draw_boxes: list[tuple[str, float, float, float, float, float]] = []

            def _ingest_results(res_list) -> None:
                nonlocal n_det
                if not res_list or res_list[0].boxes is None or len(res_list[0].boxes) == 0:
                    return
                boxes = res_list[0].boxes
                n_det = max(n_det, len(boxes))
                clss = boxes.cls.int().cpu().tolist()
                xyxys = boxes.xyxy.cpu().tolist()
                confs = boxes.conf.cpu().tolist()
                names = res_list[0].names
                for cls_i, xyxy, conf_i in zip(clss, xyxys, confs):
                    label = names.get(cls_i, str(cls_i)) if isinstance(names, dict) else names[cls_i]
                    label_s = str(label)
                    x1, y1, x2, y2 = [float(v) for v in xyxy]
                    cx = (x1 + x2) / 2.0
                    cy = (y1 + y2) / 2.0
                    area = max(0.0, x2 - x1) * max(0.0, y2 - y1)
                    prev = present.get(label_s)
                    if prev is None or conf_i > prev[3]:
                        present[label_s] = (cx, cy, area, float(conf_i))
                    draw_boxes.append((label_s, x1, y1, x2, y2, float(conf_i)))

            _ingest_results(results)
            # Second pass if lock lost the class this frame
            if tracker._lock and tracker._lock not in present:
                retry = model.predict(
                    frame,
                    conf=0.05,
                    classes=class_filter,
                    imgsz=args.imgsz,
                    verbose=False,
                )
                _ingest_results(retry)

            for direction, cls_name, reason in tracker.on_frame(present):
                if direction == "SKIP":
                    print(f"SKIP {cls_name}  ({reason}) — move closer/farther more clearly")
                    continue
                print(
                    f"{direction:3} {cls_name}  qty={tracker._qty.get(cls_name, 0)}  "
                    f"({reason})  totals in={tracker.in_count} out={tracker.out_count}"
                )
                if stockd is not None:
                    apply_inventory_delta(
                        api=stockd,
                        direction=direction,
                        yolo_class=cls_name,
                        frame=frame,
                    )

            hint_name = tracker._lock or tracker._candidate or ""
            focus = hint_name

            for label_s, x1, y1, x2, y2, conf_i in draw_boxes:
                primary = (not tracker.single) or (not tracker._lock) or (
                    label_s == tracker._lock
                )
                if tracker.single and tracker._lock and not primary:
                    color = (90, 90, 90)
                    hint = "ignored"
                else:
                    hint = tracker.live_hint(tracker._lock or label_s)
                    color = (0, 165, 255) if "→OUT" in hint else (0, 255, 0)
                xi1, yi1, xi2, yi2 = int(x1), int(y1), int(x2), int(y2)
                cv2.rectangle(annotated, (xi1, yi1), (xi2, yi2), color, 2)
                if label_s in tracker._ema:
                    ecx, ecy, _ = tracker._ema[label_s]
                    cv2.circle(annotated, (int(ecx), int(ecy)), 5, color, -1)
                path_key = tracker._lock or label_s
                path = tracker._path.get(path_key) or []
                if len(path) >= 2 and primary:
                    pts = [(int(p[0]), int(p[1])) for p in path]
                    for a, b in zip(pts, pts[1:]):
                        cv2.line(annotated, a, b, color, 2)
                cv2.putText(
                    annotated,
                    f"{label_s} {conf_i:.2f} {hint}",
                    (xi1, max(20, yi1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    color,
                    2,
                    cv2.LINE_AA,
                )

            # Ghost box while YOLO flickers mid-motion
            if tracker._lock and tracker._lock in tracker._ema and tracker._lock not in {
                b[0] for b in draw_boxes
            }:
                ecx, ecy, earea = tracker._ema[tracker._lock]
                side = max(20.0, earea ** 0.5)
                xi1 = int(ecx - side / 2)
                yi1 = int(ecy - side / 2)
                xi2 = int(ecx + side / 2)
                yi2 = int(ecy + side / 2)
                hint = tracker.live_hint(tracker._lock)
                cv2.rectangle(annotated, (xi1, yi1), (xi2, yi2), (0, 255, 255), 2)
                cv2.putText(
                    annotated,
                    f"{tracker._lock} coast {hint}",
                    (xi1, max(20, yi1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.55,
                    (0, 255, 255),
                    2,
                    cv2.LINE_AA,
                )

            frames += 1
            if args.verbose and frames % 15 == 0:
                vis = {k: v for k, v in tracker._visible.items() if v}
                print(f"… dets={n_det} visible={vis} qty={dict(tracker._qty)}")

            if args.show:
                try:
                    status = "SEEING" if present or tracker._lock else "waiting"
                    live = tracker.live_hint(focus) if focus else ""
                    cv2.putText(
                        annotated,
                        f"{status}  IN={tracker.in_count} OUT={tracker.out_count}  {live}",
                        (12, 36),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.85,
                        (0, 255, 0) if present or tracker._lock else (0, 200, 255),
                        2,
                        cv2.LINE_AA,
                    )
                    cv2.putText(
                        annotated,
                        "bigger=IN  smaller=OUT"
                        + ("  [FLIPPED]" if args.flip_dir else "")
                        + "   q=quit",
                        (12, 70),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (220, 220, 220),
                        1,
                        cv2.LINE_AA,
                    )
                    cv2.imshow("Stockd YOLO in/out", annotated)
                    if (cv2.waitKey(1) & 0xFF) == ord("q"):
                        break
                except cv2.error:
                    args.show = False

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

    print(json.dumps({"in_count": tracker.in_count, "out_count": tracker.out_count}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
