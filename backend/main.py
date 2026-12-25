from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
from routers import auth, sources, chat, export, voice, revenue_review
import os, logging

logger = logging.getLogger(__name__)

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("QueryPilot API started")
    yield
    # shutdown: cleanup sessions
    from services.session_store import cleanup_expired
    cleanup_expired()

app = FastAPI(
    title="QueryPilot API",
    description="Explore your data and check quarterly revenue against explicit rules.",
    version="1.0.0",
    lifespan=lifespan
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(sources.router)
app.include_router(chat.router)
app.include_router(export.router)
app.include_router(voice.router)
app.include_router(revenue_review.router)

@app.get("/health")
async def health():
    return {"status": "ok", "service": "QueryPilot API"}

@app.get("/")
async def root():
    return {
        "message": "QueryPilot API is running!",
        "documentation": "/docs",
        "health": "/health"
    }
