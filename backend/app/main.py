"""FastAPI application entry point.

Run locally from backend/:
    uvicorn app.main:app --reload

Interactive docs are served at http://localhost:8000/docs
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router

app = FastAPI(
    title="Anomaly Checker",
    description="Flags suspicious ledger transactions: duplicates, round numbers, "
    "statistical outliers, and Benford's Law deviations.",
    version="0.1.0",
)

# Let the Vite dev server (a different port) call this API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check, used by deployment tooling and as a quick smoke test."""
    return {"status": "ok"}


app.include_router(router)
