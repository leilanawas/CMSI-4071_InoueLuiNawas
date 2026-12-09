# Stockd. 🥬
### Smart Refrigerator Inventory Management System

## Project Description

Stockd. is a smart food inventory management system designed to help users track the food in their refrigerators, monitor expiration dates, and reduce household food waste.

By integrating computer vision, Raspberry Pi hardware, and a mobile application, Stockd. aims to automate food inventory tracking and provide users with tools such as expiration reminders, meal recommendations, and grocery suggestions.

## Features

- **Food Recognition:** Identify food items using computer vision.
- **Inventory Management:** Add, remove, and manage refrigerator items.
- **Expiration Tracking:** Monitor expiration dates and estimate food freshness.
- **Meal Recommendations:** Suggest recipes based on available ingredients.
- **Grocery Suggestions:** Help users identify items that need replenishing.
- **Manual Entry:** Allow users to manually add food items without the physical scanner.

## Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Frontend | React / JavaScript |
| Database | Supabase |
| Computer Vision | OpenCV |
| Hardware | Raspberry Pi 5, Raspberry Pi Camera |

*Update this list if your final implementation uses different technologies.*

## Project Structure

```text
Stockd/
├── backend/
│   ├── app/
│   │   └── main.py
│   ├── requirements.txt
│   └── .venv/
│
├── frontend/
│   ├── src/
│   ├── package.json
│   └── ...
│
└── README.md
```

*Note: The structure above is an example. Adjust it to match the actual repository.*

## Installation and Setup

### Prerequisites

Before running Stockd., make sure you have installed:

- Python 3
- Node.js and npm
- Git

### 1. Clone the Repository

```bash
git clone [YOUR_GITHUB_REPOSITORY_URL]
cd Stockd.
```

### 2. Start the Backend

Open your first terminal and navigate to the backend directory:

```bash
cd backend
```

Create and activate a Python virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install the required Python dependencies:

```bash
pip install -r requirements.txt
```

Start the backend server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8741
```

The backend should now be running on port **8741**.

### 3. Start the Frontend

Open a **second terminal window**. Navigate to the project's frontend directory from the repository root:

```bash
cd Stockd./frontend
```

Install the frontend dependencies:

```bash
npm install
```

Start the frontend development server:

```bash
npm run dev -- --host 0.0.0.0 --port 5174
```

The frontend should now be running on port **5174**.

### 4. Access the Application

Once both servers are running, open your browser and navigate to:

- **Frontend:** http://localhost:5174
- **Backend:** http://localhost:8741

**Important:** Both the frontend and backend must remain running simultaneously for the application to work properly. Keep both terminal windows open while using Stockd.

## Troubleshooting

- **Missing dependencies:** Make sure you have run `pip install -r requirements.txt` in the backend and `npm install` in the frontend.
- **Port already in use:** Make sure another application is not already using ports 8741 or 5174.
- **Backend connection issues:** Verify that the backend server is running before accessing the frontend.
- **Python environment issues:** Ensure that the backend virtual environment is activated before running the server.

## Contributors

- [Team Member 1]
- [Team Member 2]
- [Team Member 3]

## Project Information

Developed as a computer science project at Loyola Marymount University.
