"""
Main FastAPI application entry point.
Run locally with:  uvicorn app.main:app --reload
"""

from fastapi import FastAPI
from app.routers import extraction_router, categorization_router

app = FastAPI(
    title="Bank Automation Demo — HireAI",
    description="Bank statement extraction -> categorization -> QuickBooks sync -> missing-doc follow-ups",
    version="0.1.0",
)

app.include_router(extraction_router.router)
app.include_router(categorization_router.router)


@app.get("/")
def root():
    return {"status": "running", "service": "bank-automation-demo"}


@app.get("/health")
def health_check():
    return {"status": "ok"}
