"""FastAPI application entry point.

Run locally from backend/:
    uvicorn app.main:app --reload

Interactive docs are served at http://localhost:8000/docs
"""

from fastapi import FastAPI

from app.api.routes import router

app = FastAPI(
    title="Anomaly Checker",
    description="Flags suspicious ledger transactions: duplicates, round numbers, "
    "statistical outliers, and Benford's Law deviations.",
    version="0.1.0",
)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness check, used by deployment tooling and as a quick smoke test."""
    return {"status": "ok"}


app.include_router(router)
