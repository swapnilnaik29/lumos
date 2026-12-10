# LUMOS Admin Dashboard

Lightweight static HTML/CSS/JavaScript dashboard for device registration, administrative enable/disable, and observed heartbeat connectivity.

## Running Locally

Serve the `admin_frontend/` directory with any static HTTP server:

```bash
cd admin_frontend
python -m http.server 8080
```

Then open `http://127.0.0.1:8080` in your browser and point it to your FastAPI backend (default `http://127.0.0.1:8000`).
