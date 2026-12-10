# Stockd — User's Manual

**Course:** LMU CMSI 4071 — Senior Capstone Project  
**Team:** Mason Lui, Leila Nawas, Paige Inoue  
**Live Website:** [https://stockd.masonlui.com](https://stockd.masonlui.com)

Stockd is an Artificial Intelligence (AI) powered smart refrigerator inventory system. It tracks what goes into and out of your refrigerator, warns you before food expires, and suggests recipes based on what you currently have.

## Quick Start: Run the YOLO Camera Tracker

This is the main part of the project. You need Python 3.11 or 3.12 and a webcam. The website does not need to be running on your computer.

**Windows (PowerShell or Command Prompt):**

```powershell
cd hardware\raspberry_pi
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-yolo.txt
python yolo_inout.py --camera 0 --show --no-sync
```

**Mac / Linux:**

```bash
cd hardware/raspberry_pi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-yolo.txt
python yolo_inout.py --camera 0 --show --no-sync
```

- `--no-sync` runs detection without logging in. To send results to the live site, remove `--no-sync`, then enter your Stockd account email and password when prompted. Create the account at [https://stockd.masonlui.com](https://stockd.masonlui.com) first.
- The first run downloads the YOLO model (`yolov8n.pt`) automatically. The install is large because it includes PyTorch.
- Press `q` in the preview window to quit.

### How the Camera Tracker Works

1. **Finds food.** YOLOv8 looks at each camera frame and finds food and drink items, such as bottles, apples, bananas, and carrots. It only knows the object types in its built-in list, so some foods, like milk cartons or eggs, may not be detected.
2. **Follows each item and tracks its size.** ByteTrack keeps the same label on an item from frame to frame, even when it moves. For each item, the tracker records how big its box is over time.
3. **Waits before counting.** An item must hold still briefly before the tracker decides anything. This stops an item that is just passing by from being counted.
4. **Decides IN or OUT from size.** The tracker compares the box size at the start of the item's path with the size at the end. If the box gets bigger, the item is moving toward the camera, which counts as **IN**. If it gets smaller, the item is moving away, which counts as **OUT**. Only when the size barely changes does it fall back to up-and-down movement in the frame. Use `--flip-dir` if the directions are reversed for your camera.
5. **Counts each visit once.** The same item is not counted again until it leaves and comes back.
6. **Updates the inventory.** On **IN**, the item's quantity goes up by 1, or the item is added if it's new. On **OUT**, the quantity goes down by 1, and the item is removed when it reaches 0. If an item isn't in the inventory, an OUT does nothing and prints a message.
7. **Shows a preview.** The window shows the detected boxes, the running IN and OUT counts, and a status line.

## Which Camera Should I Use?

There are three ways to add food to Stockd. Pick the one that fits what you have:

| If you have... | Use this | Where to start |
|----------------|----------|----------------|
| **A phone** (no setup) | Phone camera on the website: **Scan** tab takes a photo and lists the food it sees | Section 6.5 |
| **A laptop with a webcam** (recommended for the demo) | Laptop camera tracker `yolo_inout.py`: watches an item move in or out and updates your inventory | Section 2.2 and Section 6.6 |
| **A Raspberry Pi with a camera** (optional hardware) | Pi camera tracker `opencv_inout.py`: hold an item in the top half to add it, bottom half to remove it | Section 6.7 |

---

## Table of Contents

1. [Easiest Way to View Stockd (No Installation Required)](#1-easiest-way-to-view-stockd-no-installation-required)
2. [How to Install the Software](#2-how-to-install-the-software)
   - [2.1 Install on a Phone (Progressive Web App)](#21-install-on-a-phone-progressive-web-app)
   - [2.2 Install the Camera Tracker on a Laptop (Windows / Mac)](#22-install-the-camera-tracker-on-a-laptop-windows--mac)
   - [2.3 Optional: Install the Full Web App Locally](#23-optional-install-the-full-web-app-locally)
3. [How to Start the Software](#3-how-to-start-the-software)
4. [How to Stop the Software](#4-how-to-stop-the-software)
5. [How to Uninstall the Software](#5-how-to-uninstall-the-software)
6. [How to Use Every Feature](#6-how-to-use-every-feature)
   - [6.1 Creating an Account, Logging In, and Logging Out](#61-creating-an-account-logging-in-and-logging-out)
   - [6.2 Managing Your Fridge Inventory (Basic)](#62-managing-your-fridge-inventory-basic)
   - [6.3 Checking Expiration Alerts](#63-checking-expiration-alerts)
   - [6.4 Viewing Recipe Suggestions](#64-viewing-recipe-suggestions)
   - [6.5 Scanning Food with Your Phone or Computer (Intermediate)](#65-scanning-food-with-your-phone-or-computer-intermediate)
   - [6.6 Using the Laptop Camera IN/OUT Tracker (Advanced)](#66-using-the-laptop-camera-inout-tracker-advanced)
   - [6.7 Using the Raspberry Pi Camera Tracker (Advanced)](#67-using-the-raspberry-pi-camera-tracker-advanced)
7. [Troubleshooting Common Problems](#7-troubleshooting-common-problems)
8. [Running Automated Tests (For Developers / Graders)](#8-running-automated-tests-for-developers--graders)
9. [Contact & Support](#9-contact--support)
10. [Glossary & Acronyms](#10-glossary--acronyms)

---

## 1. Easiest Way to View Stockd (No Installation Required)

You can use Stockd immediately in any modern web browser (Chrome, Safari, Edge, or Firefox):

1. Open your web browser and go to **[https://stockd.masonlui.com](https://stockd.masonlui.com)**.
2. Click **Sign up** to create a free account (or log in if you already have one).
3. Use the navigation bar at the top (desktop) or bottom (phone) to switch between **Inventory**, **Scan**, **Recipes**, and **Alerts**.

---

## 2. How to Install the Software

### 2.1 Install on a Phone (Progressive Web App)

Stockd can be installed on your phone's home screen as a Progressive Web App (PWA) so it opens full-screen like a native app.

- **On iPhone (Safari):**
  1. Open Safari and visit `https://stockd.masonlui.com`.
  2. Tap the **Share** button (the square icon with an upward arrow at the bottom of the screen).
  3. Scroll down and tap **Add to Home Screen**.
  4. Tap **Add** in the upper-right corner.
- **On Android (Chrome):**
  1. Open Chrome and visit `https://stockd.masonlui.com`.
  2. Tap the **three-dot menu (⋮)** in the upper-right corner.
  3. Tap **Add to Home screen** (or **Install app**) and confirm by tapping **Add**.

### 2.2 Install the Camera Tracker on a Laptop (Windows / Mac)

The camera tracker uses your laptop's built-in webcam and the You Only Look Once (YOLO) object-detection model to automatically detect items moving into or out of your fridge and sync them to `https://stockd.masonlui.com`.

**Before you start:** create an account on [https://stockd.masonlui.com](https://stockd.masonlui.com) (click **Sign up**). The tracker logs in with that same email and password. To test the camera without an account, use `--no-sync` (see below).

**Requirements:** Python 3.10 or newer ([python.org/downloads](https://www.python.org/downloads/)) and a webcam.

#### On Windows (PowerShell or Command Prompt)

1. Open the Start Menu, type **PowerShell** (or **Command Prompt**), and press **Enter**.
2. Navigate into the project's camera folder and install the dependencies:

```powershell
cd hardware\raspberry_pi
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-yolo.txt
```

#### On Mac / Linux (Terminal)

```bash
cd hardware/raspberry_pi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-yolo.txt
```

> **Note:** `requirements-yolo.txt` installs all required Python packages (`ultralytics`, `opencv-python`, `httpx`, `numpy`) in a single command. The YOLOv8 model file (`yolov8n.pt`) downloads automatically the first time you run the tracker.

### 2.3 Optional: Install the Full Web App Locally

You only need this if you want to run the website and Application Programming Interface (API) server on your own computer instead of using `https://stockd.masonlui.com`. It runs in **mock mode** with zero API keys required.

**Requirements:** Python 3.10+ and Node.js 20+ ([nodejs.org](https://nodejs.org/)).

1. **Install the Backend:**
   ```bash
   cd backend
   python3 -m venv .venv
   source .venv/bin/activate        # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. **Install the Frontend:**
   ```bash
   cd frontend
   npm install
   ```
3. *(Optional)* To connect your own OpenAI or Supabase keys, copy `.env.example` to `backend/.env` and `frontend/.env` and fill in the values. Leave them blank to use built-in mock mode.

---

## 3. How to Start the Software

### Option A — Live Website (Recommended)
Open **[https://stockd.masonlui.com](https://stockd.masonlui.com)** in your browser (or tap the **Stockd** icon on your phone's home screen).

### Option B — Laptop Camera Tracker (Windows)
Open PowerShell/Command Prompt in `hardware\raspberry_pi`:
```powershell
.venv\Scripts\activate
python yolo_inout.py --camera 0 --show
```
- On **Mac / Linux**, replace `.venv\Scripts\activate` with `source .venv/bin/activate`.
- When prompted, enter the email and password for your Stockd account (or pass `--email` / `--password`, or set `STOCKD_EMAIL` / `STOCKD_PASSWORD`).
- A live camera preview window will open.
- To test the camera **without** logging in or syncing to the website, add `--no-sync`:
  ```powershell
  python yolo_inout.py --camera 0 --show --no-sync
  ```

### Option C — Local Web App (Two Terminals)
- **Terminal 1 (Backend API):**
  ```bash
  cd backend
  source .venv/bin/activate        # Windows: .venv\Scripts\activate
  uvicorn app.main:app --reload --host 0.0.0.0 --port 8741
  ```
- **Terminal 2 (Frontend Website):**
  ```bash
  cd frontend
  npm run dev -- --host 0.0.0.0 --port 5174
  ```
- Open **[http://127.0.0.1:5174](http://127.0.0.1:5174)** in your browser.

---

## 4. How to Stop the Software

- **Web App (Browser):** Close the browser tab by clicking the **X** on the tab, or close the browser window by clicking the **X** in the upper-right corner (Windows) or the red circle in the upper-left corner (Mac).
- **Phone App (PWA):** Swipe up from the bottom of your screen to return to the home screen, or swipe the Stockd card up in your app switcher to close it.
- **Laptop Camera Tracker:** Click inside the camera preview window and press the **`q`** key on your keyboard. You can also click inside the terminal window and press **`Ctrl + C`**.
- **Local Backend / Frontend Servers:** Click inside each terminal window and press **`Ctrl + C`** to stop the server.

---

## 5. How to Uninstall the Software

- **Phone App (PWA):**
  - **iPhone:** Press and hold the **Stockd** icon on your home screen → tap **Delete Bookmark** (or **Remove App**) → confirm **Delete**.
  - **Android:** Press and hold the **Stockd** icon → tap **Uninstall** (or drag it to **Remove** at the top of the screen).
- **Laptop Camera Tracker / Local Web App:**
  1. Stop any running terminals or camera windows (see Section 4).
  2. Delete the `Stockd.` project folder from your computer (this removes all source files and the `.venv` / `node_modules` folders inside it).
  3. Empty your Recycle Bin (Windows) or Trash (Mac) if you want to free disk space immediately.

---

## 6. How to Use Every Feature

### 6.1 Creating an Account, Logging In, and Logging Out

1. On the login screen, click the **Sign up** tab, enter an email address and password, and click **Create account**.
2. On future visits, enter your email and password on the **Log in** tab and click **Sign in**.
3. Clicking the **Stockd.** logo in the top-left corner returns you to your Inventory home screen at any time.
4. To log out, click the **Settings** (gear) icon in the top-right corner and click **Log out**.

### 6.2 Managing Your Fridge Inventory (Basic)

The **Inventory** tab is your home screen. It lists every item currently in your refrigerator along with its quantity, unit, and expiration status.

- **Add an item manually:** Click the **+ Add item** button, enter the item name (e.g., `Milk`), quantity, unit (e.g., `gallon` or `count`), and optional expiration date, then click **Save**.
- **Edit an item:** Click any item row to update its name, quantity, or expiration date, then click **Save**.
- **Delete an item:** Open an item or click its delete button to remove it from your fridge.
- **Search:** Type into the search bar at the top of the Inventory list to filter items by name.
- **Color-coded expiration badges:** Items expiring soon are highlighted in **yellow/amber**; expired items are highlighted in **red**.

### 6.3 Checking Expiration Alerts

Click the **bell icon** (or **Alerts** tab) to view:
- **Expired** items that should be thrown out.
- **Expiring soon** ("Use first") items so you can eat them before they spoil.
- Recent inventory activity.

### 6.4 Viewing Recipe Suggestions

Click the **Recipes** tab to see meal ideas generated from what is currently in your fridge.

- Each recipe card shows how many ingredients you **have** versus how many you still **need**.
- Click any recipe card to view the full ingredient list and step-by-step cooking instructions.
- Click **← Recipes** in the top-left corner to return to the list.
- **Note:** The first time you open Recipes for a given fridge state, AI generates custom recipes, which can take **20–60 seconds**. After that, the list is cached so switching tabs is fast.

### 6.5 Scanning Food with Your Phone or Computer (Intermediate)

**Phone camera vs. Pi/laptop camera:** The phone camera takes a picture of the fridge and asks the AI what is in it. It does not track items moving in and out. The Raspberry Pi and laptop cameras (Sections 6.6 and 6.7) watch the item itself as it moves and decide IN or OUT from its movement.

| | Phone (Scan / Live in the website) | Laptop or Raspberry Pi camera tracker |
|---|---|---|
| What the camera does | Takes a photo of the fridge or shelf | Watches a video stream for a single item moving |
| How it decides | AI reads the photo and lists the food it sees | Movement: a bigger box means IN, a smaller box means OUT (laptop) or hold in top/bottom half (Pi) |
| Who confirms | You review the list and click **Confirm** | The tracker updates the inventory on its own |
| Best for | Adding a batch of groceries at once | Logging single items as they go in or out |

Click the **Scan** tab to add or remove items using photos:

- **One-Shot Scan:** Take a photo (on phone) or upload an image (on laptop). Stockd analyzes the image, lists detected food items, and lets you review/edit before clicking **Confirm** to add them to your Inventory.
- **Before / After Reconciliation:** Take a "before" photo and an "after" photo of your fridge shelf to detect which items were added or removed.
- **Live Watch:** Open the **Live** mode to continuously watch a camera feed for motion and trigger scans automatically.

### 6.6 Using the Laptop Camera IN/OUT Tracker (Advanced)

When running `python yolo_inout.py --camera 0 --show` on your laptop:

1. Hold a food item in front of your webcam and move it **toward** the camera (box gets **bigger**) → detected as **IN (+1)** and added to your Stockd Inventory.
2. Move a food item **away** from the camera (box gets **smaller**) → detected as **OUT (−1)** and removed from your Stockd Inventory.
3. If the direction feels reversed for your setup, stop the script (`q`) and re-run with `--flip-dir`.
4. Refresh the **Inventory** tab on `https://stockd.masonlui.com` to see the updated count.

### 6.7 Using the Raspberry Pi Camera Tracker (Advanced)

On a Raspberry Pi 3 (which does not support PyTorch/YOLO), use the lightweight OpenCV-only hold-to-scan tracker:

```bash
cd hardware/raspberry_pi
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python opencv_inout.py --camera 0
```

- Hold an item in the **top half** of the frame to scan **IN**; hold it in the **bottom half** to scan **OUT**.
- Add `--show` if a monitor is attached to the Raspberry Pi.

---

## 7. Troubleshooting Common Problems

| Problem | Likely Cause | How to Fix It |
|---------|--------------|---------------|
| **Recipes tab takes a long time on first open** | OpenAI is generating custom recipes from your fridge items. | Wait up to 60 seconds on the first load; later tab switches use the cached list. |
| **Windows says `running scripts is disabled` when running `.venv\Scripts\activate`** | PowerShell execution policy blocks activation scripts by default. | Use **Command Prompt (cmd)** instead, or run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` in PowerShell once. |
| **Webcam preview window does not open** | Another app (Zoom, Teams, browser) is using the camera, or camera index `0` is wrong. | Close other camera apps, or try `--camera 1` instead of `--camera 0`. |
| **IN and OUT directions feel backwards in `yolo_inout.py`** | Camera mounting angle is inverted relative to default. | Re-run with `--flip-dir`. |
| **"Request timed out" on the live website** | The cloud server is waking up or temporarily busy. | Wait 10–15 seconds and refresh the page. |
| **Local frontend cannot reach local backend** | Backend server is not running on port `8741`. | Verify `http://127.0.0.1:8741/api/health` returns `{"status":"ok",...}`. |

---

## 8. Running Automated Tests (For Developers / Graders)

**Backend unit & API tests:**
```bash
cd backend
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pytest -q
```

**Frontend typecheck, production build, and lint:**
```bash
cd frontend
npm run build
npm run lint
```

---

## 9. Contact & Support

If you encounter an issue or have questions about running Stockd, please contact the project team:

- **Team:** Mason Lui, Leila Nawas, Paige Inoue (LMU CMSI 4071)
- **Questions or problems:** Open an issue in this GitHub repository's **Issues** tab and describe what you tried and what happened.

---

## 10. Glossary & Acronyms

| Term / Acronym | Meaning |
|----------------|---------|
| **AI** | Artificial Intelligence — used by Stockd to identify food items in photos and generate recipe suggestions. |
| **API** | Application Programming Interface — the backend web service that stores inventory and communicates with the website and camera client. |
| **Mock Mode** | A built-in demonstration mode that stores data in memory and returns sample vision/recipe results without requiring paid cloud API keys. |
| **OpenCV** | Open Source Computer Vision Library — software used to read webcam frames and detect motion. |
| **PWA** | Progressive Web App — a website that can be added to a phone's home screen and used like a regular mobile app. |
| **RLS** | Row-Level Security — a database rule ensuring each user can only read and modify their own fridge inventory. |
| **URL** | Uniform Resource Locator — a web address such as `https://stockd.masonlui.com`. |
| **Virtual Environment (`.venv`)** | An isolated Python folder that keeps this project's packages separate from the rest of your computer. |
| **YOLO** | You Only Look Once — a real-time object-detection AI model used by the laptop camera tracker (`yolo_inout.py`). |
