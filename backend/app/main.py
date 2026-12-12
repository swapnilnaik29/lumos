"""LUMOS FastAPI application entrypoint."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    analytics,
    camera,
    desk_timer,
    devices,
    display,
    health,
    productivity,
    profile,
    sessions,
    voice,
)
from app.api.websocket import routes as ws_routes
from app.core.config import get_settings
from app.core.device_benchmark import run_inference_benchmark
from app.core.logging import setup_logging
from app.database.repositories.repositories import (
    get_or_create_default_device,
    get_or_create_profile,
    recover_interrupted_sessions,
)
from app.database.session import SessionLocal, init_db
from app.mcp.server import get_mcp_app, mcp_server
from app.mcp.tool_registry import cancel_background_tasks
from app.services.camera.stream_server import camera_stream_server
from app.services.camera.udp_receiver import udp_frame_receiver
from app.services.vision.pipeline import vision_pipeline
from app.voice.conversation_service import conversation_service
from app.voice.stt_service import stt_service
from app.voice.tts_service import tts_service

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    setup_logging(settings.log_level)
    settings.validate_voice_config()
    init_db()

    with SessionLocal() as db:
        get_or_create_profile(db)
        get_or_create_default_device(db)
        recovered = recover_interrupted_sessions(db)
        if recovered:
            logger.warning(
                "Restart recovery policy applied: marked %d active session(s) as interrupted_by_restart",
                recovered,
            )

    if settings.enable_gpu_benchmark:
        app.state.benchmark_result = run_inference_benchmark(settings.inference_device)
    else:
        app.state.benchmark_result = None

    selected_device = (
        app.state.benchmark_result.selected_device
        if app.state.benchmark_result is not None
        else (settings.inference_device if settings.inference_device in ("cpu", "cuda") else "cpu")
    )
    loop = asyncio.get_running_loop()
    udp_started = False
    vision_started = False
    stream_started = False
    try:
        vision_pipeline.start(loop, inference_device=selected_device)
        vision_started = True
        await camera_stream_server.start(host=settings.host, port=settings.camera_stream_port)
        stream_started = True
        if settings.enable_udp_camera:
            udp_frame_receiver.start(host=settings.host, port=settings.camera_udp_port)
            udp_started = True
        async with mcp_server.session_manager.run():
            yield
    finally:
        if udp_started:
            udp_frame_receiver.stop()
        if stream_started:
            await camera_stream_server.stop()
        if vision_started:
            vision_pipeline.stop()
        await cancel_background_tasks()
        await conversation_service.close()
        await stt_service.close()
        await tts_service.close()


def create_app() -> FastAPI:
    app = FastAPI(
        title="LUMOS — AI-Powered Smart Desk Assistant",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(camera.router)
    app.include_router(devices.router)
    app.include_router(profile.router)
    app.include_router(sessions.router)
    app.include_router(analytics.router)
    app.include_router(productivity.router)
    app.include_router(display.router)
    app.include_router(display.swipe_router)
    app.include_router(desk_timer.router)
    app.include_router(voice.router)
    app.include_router(ws_routes.router)
    app.mount("/mcp", get_mcp_app())

    return app


app = create_app()
