# Stockd Phase 5 — Camera client (Pi + laptop)

Captures a frame and calls the **same** backend APIs as the phone Scan / Live UI:

1. `POST /api/auth/login`
2. `POST /api/recognition/analyze` (multipart JPEG)
3. Optional `POST /api/recognition/confirm`

| Capture mode | Flag | Hardware |
|--------------|------|----------|
| USB / laptop webcam | `--camera 0` | Any OpenCV webcam |
| **Pi Camera Module (CSI)** | `--picamera` | Ribbon camera + **Picamera2** |
| Still image | `--image path.jpg` | No camera |

---

## On the Raspberry Pi (Camera Module)

### 1. Enable the camera

```bash
sudo raspi-config
# Interface Options → Camera → Enable
# (or use Raspberry Pi Configuration → Interfaces → Camera)
sudo reboot
```

Check the sensor is seen:

```bash
libcamera-hello --list-cameras
# or older: vcgencmd get_camera
```

### 2. Install Picamera2 + client deps

```bash
cd ~/Stockd./hardware/raspberry_pi   # your clone path
sudo apt update
sudo apt install -y python3-picamera2 python3-opencv
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -r requirements.txt
```

`--system-site-packages` lets the venv import apt’s `picamera2`.

### 3. Point at Stockd API

**API on the same Pi:**

```bash
# terminal 1 — app
cd ~/Stockd.
./scripts/start-on-pi.sh

# terminal 2 — camera
cd ~/Stockd./hardware/raspberry_pi
source .venv/bin/activate
python client.py --api http://127.0.0.1:8741 --picamera --dry-run --save-capture /tmp/stockd.jpg
```

**Or API on Railway:**

```bash
python client.py --api https://stockd.masonlui.com --picamera --confirm
```

### 4. Helper script

From repo root on the Pi:

```bash
chmod +x scripts/run-pi-camera.sh
./scripts/run-pi-camera.sh                     # CSI, dry-run
./scripts/run-pi-camera.sh --wait-motion --confirm
./scripts/run-pi-camera.sh --usb --confirm     # USB webcam instead
STOCKD_API=https://stockd.masonlui.com ./scripts/run-pi-camera.sh --confirm
```

Demo login: `demo@stockd.app` / `demo1234`

---

## USB webcam on the Pi

```bash
ls /dev/video*
python client.py --api http://127.0.0.1:8741 --camera 0 --dry-run
python client.py --api http://127.0.0.1:8741 --camera 0 --wait-motion --confirm
```

---

## Motion trigger (OpenCV)

`--wait-motion` tracks **in/out at the doorway**: it watches for motion, then picks the best lit frame while an item/hand is moving through the view (not an empty shelf after you leave).

Aim the webcam at the fridge **opening** so packages pass through the frame when you put them in or take them out.

Near-black frames (door closed / lens covered) are **skipped**. Empty doorway shots do **not** wipe inventory.

## IN/OUT on Pi 3 (OpenCV — no YOLO)

Pi 3 cannot run current Ultralytics/torch (`Illegal instruction`). Use this instead:

```bash
cd hardware/raspberry_pi
source .venv/bin/activate
python opencv_inout.py --camera 0 --show
```

- **Bigger** moving blob → **IN**
- **Smaller** → **OUT**
- Syncs to Stockd by default; add `--identify` to name the item via cloud vision

## YOLO in/out → Stockd app (Mac / Pi 4+)

Box size through the frame:
- **Bigger** box → **IN** (+1)
- **Smaller** box → **OUT** (−1)
- Use `--flip-dir` if that feels reversed for your camera

```bash
cd hardware/raspberry_pi
source .venv/bin/activate
pip install -r requirements-yolo.txt
python yolo_inout.py --camera 0 --show -v
python yolo_inout.py --camera 0 --show --no-sync
python yolo_inout.py --camera 0 --show --model best.pt
```

Or from repo root: `./scripts/run-pi-yolo-inout.sh`

| Approach | Strength | Weakness |
|----------|----------|----------|
| OpenCV motion (`client.py --wait-motion`) | Light on Pi 3 | No toward/away |
| OpenCV in/out (`opencv_inout.py`) | Real IN/OUT on Pi 3 | No class labels unless `--identify` |
| YOLO motion (`yolo_inout.py`) | Class + IN/OUT | Needs Mac or Pi 4+ |

GPIO door-close → capture is still future work; same analyze/confirm APIs when you add it.

## Always-on mode (auto-rearm on motion)

From repo root on the Pi:

```bash
chmod +x scripts/run-pi-camera-daemon.sh
STOCKD_API=https://stockd.masonlui.com ./scripts/run-pi-camera-daemon.sh --usb
```

This runs forever:
1) wait for motion, 2) analyze/confirm, 3) re-arm.

### Start on boot with systemd

Create `/etc/systemd/system/stockd-camera.service`:

```ini
[Unit]
Description=Stockd camera motion daemon
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=pi
WorkingDirectory=/home/pi/Desktop/Stockd.
Environment=STOCKD_API=https://stockd.masonlui.com
ExecStart=/home/pi/Desktop/Stockd./scripts/run-pi-camera-daemon.sh --usb
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
```

Then enable:

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now stockd-camera.service
sudo systemctl status stockd-camera.service
journalctl -u stockd-camera.service -f
```

---

## Layout

| Path | Role |
|------|------|
| `client.py` | CLI (OpenCV motion → Stockd) |
| `yolo_inout.py` | YOLO tripwire IN/OUT (+ optional Stockd) |
| `api.py` | Stockd HTTP client |
| `capture.py` | Webcam / File / **Picamera2** |
| `motion.py` | Frame-diff / doorway trigger |
| `requirements.txt` | httpx, OpenCV, numpy |
| `requirements-yolo.txt` | + ultralytics |
| `tests/` | Unit tests (no camera) |

---

## Tests (on Mac or Pi)

```bash
cd hardware/raspberry_pi
source .venv/bin/activate
pytest -q
```

---

## Troubleshooting

| Symptom | Fix |
|---------|-----|
| `picamera2 is not installed` | `sudo apt install -y python3-picamera2` and recreate venv with `--system-site-packages` |
| `Cannot open camera index 0` | Plug in USB cam, try `--camera 1`, or use `--picamera` |
| Analyze works but labels are mock | Set `OPENAI_API_KEY` on the **API** host (Pi backend or Railway) |
| `Backend not reachable` | Start `./scripts/start-on-pi.sh` or set `STOCKD_API` |
