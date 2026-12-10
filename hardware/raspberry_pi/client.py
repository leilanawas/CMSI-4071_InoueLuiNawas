#!/usr/bin/env python3
"""Stockd Phase 5 camera client.

Captures a frame (USB webcam, Pi Camera Module, or still image) and calls the
same backend APIs as the phone Scan / Live UI:

  POST /api/recognition/analyze
  POST /api/recognition/confirm

Examples:
  python client.py --image fridge.jpg --dry-run
  python client.py --camera 0 --confirm
  python client.py --picamera --wait-motion --confirm
  python client.py --picamera --api https://stockd.masonlui.com --confirm
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from api import StockdApiError, StockdClient
from capture import (
    CaptureError,
    CaptureProvider,
    FileCapture,
    Picamera2Capture,
    WebcamCapture,
    encode_jpeg,
    picamera2_available,
)
from motion import is_too_dark, wait_for_motion


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=(
            "Stockd camera client — capture → analyze/confirm. "
            "Use --picamera for CSI Camera Module, --camera for USB webcam."
        )
    )
    p.add_argument(
        "--api",
        default="http://127.0.0.1:8741",
        help="Stockd API base URL (default: http://127.0.0.1:8741)",
    )
    p.add_argument("--email", default="demo@stockd.app", help="Login email")
    p.add_argument("--password", default="demo1234", help="Login password")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--image",
        type=Path,
        help="Still image path (no camera — CI / dry demos)",
    )
    src.add_argument(
        "--camera",
        type=int,
        nargs="?",
        const=0,
        help="OpenCV USB/webcam index (default 0 if flag present)",
    )
    src.add_argument(
        "--picamera",
        action="store_true",
        help="Use Raspberry Pi Camera Module via Picamera2 (CSI)",
    )
    p.add_argument(
        "--wait-motion",
        action="store_true",
        help="Wait for scene change before capture (camera only; software motion, not GPIO)",
    )
    p.add_argument(
        "--motion-threshold",
        type=float,
        default=4.0,
        help="Motion sensitivity (lower = easier/faster trigger; default 4)",
    )
    p.add_argument(
        "--preview",
        action="store_true",
        help="Show a live camera window while waiting for motion (press q/Esc to capture now)",
    )
    p.add_argument(
        "--confirm",
        action="store_true",
        help="Auto-confirm: accept all to-add detections and all to-remove items",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze only — never call confirm",
    )
    p.add_argument(
        "--save-capture",
        type=Path,
        help="Optional path to write the JPEG that was uploaded",
    )
    p.add_argument("-v", "--verbose", action="store_true")
    return p


def open_live_capture(args: argparse.Namespace) -> tuple[CaptureProvider, str]:
    if args.picamera:
        if not picamera2_available():
            raise CaptureError(
                "picamera2 not available. Install on the Pi:\n"
                "  sudo apt install -y python3-picamera2\n"
                "Or use a USB webcam: python client.py --camera 0 --dry-run"
            )
        return Picamera2Capture(), "picamera2"
    return WebcamCapture(device_index=int(args.camera)), f"camera:{args.camera}"


def print_plan(analysis: dict) -> None:
    print("\n=== Recognition ===")
    print(f"provider: {analysis.get('provider')}  mock={analysis.get('mock')}")
    print(analysis.get("message", ""))
    if analysis.get("reconciliation_message"):
        print(analysis["reconciliation_message"])

    detections = analysis.get("detections") or []
    adds = [d for d in detections if d.get("role", "add") == "add"]
    matched = [d for d in detections if d.get("role") == "matched"]
    removals = analysis.get("to_remove") or []
    unchanged = analysis.get("unchanged") or []

    print(f"\nEntered (add): {len(adds)}")
    for d in adds:
        print(f"  + {d['name']}  qty={d['quantity']} {d['unit']}  conf={d['confidence']:.2f}")

    print(f"Left (remove): {len(removals)}")
    for r in removals:
        print(f"  - {r['name']}  qty={r['quantity']} {r['unit']}")

    print(f"Still there: {len(unchanged) or len(matched)}")
    for u in unchanged:
        print(f"  = {u['name']}  (matched “{u.get('matched_label')}”)")


def auto_confirm_payload(analysis: dict) -> tuple[list[dict], list[dict]]:
    """Build confirm payload for doorway in/out tracking.

    Accepts items marked add. Only accepts removals when the model also saw
    food in the frame — an empty fridge shelf shot must not wipe inventory.
    """
    raw_detections = analysis.get("detections") or []
    adds = [d for d in raw_detections if d.get("role", "add") == "add"]
    saw_food = len(raw_detections) > 0

    detections = []
    for d in raw_detections:
        detections.append(
            {
                "id": d["id"],
                "name": d["name"],
                "category": d["category"],
                "quantity": d["quantity"],
                "unit": d["unit"],
                "accepted": d.get("role", "add") == "add",
            }
        )

    # Doorway mode: empty / no-food frames should not mass-remove inventory.
    if not saw_food:
        return detections, []

    removals = [
        {"item_id": r["item_id"], "accepted": True}
        for r in (analysis.get("to_remove") or [])
    ]
    # If we only saw brand-new adds and the model also wants to clear many
    # unmatched items, still allow removals — but if there are zero adds and
    # many removals from a sparse doorway glance, be conservative: only remove
    # when at least one item was positively seen (matched/add) in-frame.
    if not adds and len(removals) > 3 and not any(
        d.get("role") == "matched" for d in raw_detections
    ):
        return detections, []

    return detections, removals


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.wait_motion and args.image is not None:
        print("--wait-motion requires --camera or --picamera", file=sys.stderr)
        return 2
    if args.confirm and args.dry_run:
        print("Choose either --confirm or --dry-run, not both", file=sys.stderr)
        return 2

    print("Stockd camera client — USB (--camera) or Pi CSI (--picamera)")

    try:
        with StockdClient(args.api) as api:
            health = api.health()
            if args.verbose:
                print("health:", json.dumps(health))
            api.login(args.email, args.password)
            print(f"Logged in as {args.email} → {args.api}")

            if args.image is not None:
                capture: CaptureProvider = FileCapture(args.image)
                jpeg = capture.grab_jpeg()
                source = f"file:{args.image}"
            else:
                capture, source = open_live_capture(args)
                try:
                    if args.wait_motion:
                        print(
                            "Waiting for in/out activity at the fridge doorway… "
                            "(pass the item through the camera view; --preview: press q to snap)"
                        )
                        frame = wait_for_motion(
                            capture.grab_bgr,
                            threshold=args.motion_threshold,
                            preview=args.preview,
                            verbose=args.verbose,
                        )
                        if is_too_dark(frame):
                            raise CaptureError(
                                "Captured frame is too dark (fridge closed / lens covered). "
                                "Skipping inventory update."
                            )
                        jpeg = encode_jpeg(frame)
                    else:
                        jpeg = capture.grab_jpeg()
                        if args.preview:
                            import cv2
                            import numpy as np

                            arr = np.frombuffer(jpeg, dtype=np.uint8)
                            shown = cv2.imdecode(arr, cv2.IMREAD_COLOR)
                            if shown is not None:
                                cv2.imwrite("/tmp/stockd-preview.jpg", shown)
                                try:
                                    cv2.imshow("Stockd camera (captured)", shown)
                                    cv2.waitKey(800)
                                    cv2.destroyAllWindows()
                                except cv2.error:
                                    print("Saved preview → /tmp/stockd-preview.jpg")
                finally:
                    capture.close()

            # Final guard: never analyze a near-black frame (door closed).
            import cv2
            import numpy as np

            arr = np.frombuffer(jpeg, dtype=np.uint8)
            decoded = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if decoded is not None and is_too_dark(decoded):
                print(
                    "Frame too dark — skipping analyze/confirm "
                    "(closing the fridge should not clear inventory).",
                    flush=True,
                )
                return 0

            if args.save_capture:
                args.save_capture.parent.mkdir(parents=True, exist_ok=True)
                args.save_capture.write_bytes(jpeg)
                print(f"Wrote capture → {args.save_capture}")
            else:
                # Always keep the last upload viewable on the Pi for demos/debug.
                last = Path("/tmp/stockd-last.jpg")
                last.write_bytes(jpeg)
                print(f"Wrote capture → {last}")

            print(f"Uploading {len(jpeg)} bytes from {source}…")
            analysis = api.analyze_image_bytes(jpeg)
            print_plan(analysis)

            if args.dry_run or not args.confirm:
                if not args.confirm:
                    print("\nDry analyze only. Re-run with --confirm to apply inventory changes.")
                return 0

            detections, removals = auto_confirm_payload(analysis)
            accepted_adds = sum(1 for d in detections if d.get("accepted"))
            if accepted_adds == 0 and len(removals) == 0:
                print(
                    "\nNo clear in/out item to confirm "
                    "(empty doorway / no food seen). Inventory unchanged.",
                    flush=True,
                )
                return 0

            result = api.confirm(
                analysis["scan_session_id"],
                detections,
                removals,
            )
            print("\n=== Confirmed ===")
            print(result.get("message"))
            print(f"added={len(result.get('added') or [])} removed={len(result.get('removed') or [])}")
            return 0

    except (StockdApiError, CaptureError, TimeoutError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
