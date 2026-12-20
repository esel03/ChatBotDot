import os
from pathlib import Path
from secrets import compare_digest
from typing import Annotated
from uuid import UUID

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .contracts import Profile, Turn
from .integrations import Codex, IntegrationError, SpeechToText, TextToSpeech, Wikipedia
from .service import Assistant, EmptyTranscript
from .store import Store


ROOT = Path(__file__).resolve().parents[1]
MAX_AUDIO = 10 * 1024 * 1024


class ProfileRequest(BaseModel):
    description: str = Field(min_length=1, max_length=4000)


def create_app(assistant: Assistant | None = None) -> FastAPI:
    data = Path(os.environ.get("VOICE_DATA_DIR", str(ROOT / "data"))).resolve()
    data.mkdir(mode=0o700, parents=True, exist_ok=True)
    if assistant is None:
        assistant = Assistant(
            Store(data / "voice.sqlite3"), Codex(data), Wikipedia(),
            SpeechToText(data, os.environ.get("WHISPER_MODEL", "Systran/faster-whisper-small")),
            TextToSpeech(data, Path(os.environ.get("SILERO_MODEL", str(data / "models" / "v4_ru.pt")))),
        )

    token = os.environ.get("VOICE_ACCESS_TOKEN", "").encode()
    origins = os.environ.get("VOICE_FRONTEND_ORIGINS", "").split()
    if origins and not token:
        raise RuntimeError("VOICE_ACCESS_TOKEN is required for a separate frontend.")

    def authorize(request: Request) -> None:
        if not token:
            if request.client and request.client.host in {"127.0.0.1", "::1"}:
                return
            raise HTTPException(503, "Для внешнего доступа настройте VOICE_ACCESS_TOKEN.")
        supplied = request.headers.get("authorization", "")
        if not supplied.startswith("Bearer ") or not compare_digest(supplied[7:].encode(), token):
            raise HTTPException(401, "Введите ключ доступа.")

    protected = [Depends(authorize)]
    app = FastAPI(title="Голосовой блокнот")
    if origins:
        app.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_methods=["GET", "POST", "PUT"],
            allow_headers=["Authorization", "Content-Type"],
        )

    @app.exception_handler(IntegrationError)
    def integration_error(request: Request, error: IntegrationError):
        return JSONResponse(status_code=502, content={"detail": str(error)})

    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/turns", dependencies=protected)
    def turns() -> list[Turn]:
        return assistant.store.turns()

    @app.post("/api/turns", dependencies=protected)
    def turn(
        request_id: Annotated[UUID, Form()],
        text: Annotated[str, Form(max_length=4000)] = "",
        audio: Annotated[UploadFile | None, File()] = None,
    ) -> Turn:
        if bool(text.strip()) == bool(audio):
            raise HTTPException(422, "Передайте текст или одну аудиозапись.")
        recording = audio.file.read(MAX_AUDIO + 1) if audio else None
        if audio and not recording:
            raise HTTPException(422, "Запись пуста.")
        if recording and len(recording) > MAX_AUDIO:
            raise HTTPException(413, "Запись превышает 10 МБ.")
        try:
            return assistant.turn(str(request_id), text, recording)
        except EmptyTranscript as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/turns/{turn_id}/audio", dependencies=protected)
    def audio_reply(turn_id: UUID):
        result = assistant.store.turn(str(turn_id))
        if not result:
            raise HTTPException(404, "Реплика не найдена.")
        return Response(assistant.audio(result), media_type="audio/wav", headers={"Cache-Control": "no-store"})

    @app.get("/api/events", dependencies=protected)
    def events():
        return assistant.store.events()

    @app.get("/api/profile", dependencies=protected)
    def profile() -> Profile:
        return assistant.store.profile()

    @app.put("/api/profile", dependencies=protected)
    def set_profile(payload: ProfileRequest) -> Profile:
        return assistant.compile_profile(payload.description)

    frontend = ROOT / "frontend" / "dist"
    if frontend.is_dir():
        app.mount("/", StaticFiles(directory=frontend, html=True), name="frontend")

    return app
