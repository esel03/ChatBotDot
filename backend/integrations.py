import io
import json
import subprocess
import textwrap
import wave
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import TypeVar
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pydantic import BaseModel

from .contracts import Source


class IntegrationError(Exception):
    pass


Model = TypeVar("Model", bound=BaseModel)


class Codex:
    def __init__(self, runtime: Path):
        self.runtime = runtime

    def run(self, schema: type[Model], instruction: str, data: dict) -> Model:
        # Keep user text in stdin and keep bot data outside Codex's working directory.
        with TemporaryDirectory(dir=self.runtime, prefix="codex-") as directory:
            workdir = Path(directory)
            schema_file = workdir / "schema.json"
            result_file = workdir / "result.json"
            schema_file.write_text(json.dumps(schema.model_json_schema()), encoding="utf-8")
            command = [
                "codex", "-a", "never", "exec", "--ephemeral", "--ignore-user-config",
                "--sandbox", "read-only", "--disable", "shell_tool",
                "--disable", "apps", "--disable", "plugins",
                "-c", 'web_search="disabled"', "--skip-git-repo-check", "-C", directory,
                "--output-schema", str(schema_file), "-o", str(result_file), "-",
            ]
            try:
                result = subprocess.run(
                    command, input=instruction + "\n\nВходные данные JSON:\n" +
                    json.dumps(data, ensure_ascii=False), text=True, capture_output=True, timeout=90,
                )
                if result.returncode:
                    diagnostics = result.stderr + result.stdout
                    if "Domain forbidden" in diagnostics:
                        raise IntegrationError("Сетевые настройки машины блокируют доступ Codex CLI.")
                    if any(message in diagnostics for message in (
                        "401 Unauthorized", "Please sign in again", "Could not parse your authentication token",
                    )):
                        raise IntegrationError("Для Codex CLI требуется повторный вход в ChatGPT.")
                    raise IntegrationError("Codex CLI не ответил. Проверьте доступ и авторизацию.")
                return schema.model_validate_json(result_file.read_text(encoding="utf-8"))
            except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
                raise IntegrationError("Не удалось получить ответ Codex CLI.") from exc


class Wikipedia:
    def search(self, query: str) -> list[Source]:
        parameters = urlencode({
            "action": "query", "generator": "search", "gsrsearch": query, "gsrlimit": 4, "exlimit": 4,
            "prop": "extracts|info", "inprop": "url", "exintro": 1, "explaintext": 1,
            "format": "json", "formatversion": 2,
        })
        request = Request(
            f"https://ru.wikipedia.org/w/api.php?{parameters}",
            headers={"User-Agent": "PersonalVoiceNotebook/0.1 (local Codex Cloud prototype)"},
        )
        try:
            with urlopen(request, timeout=15) as response:
                payload = json.load(response)
            if "error" in payload:
                raise ValueError(payload["error"].get("code"))
            pages = payload.get("query", {}).get("pages", [])
            return [
                Source(title=page["title"], url=page["fullurl"], excerpt=page.get("extract", "")[:3000])
                for page in sorted(pages, key=lambda page: page.get("index", 0))
            ]
        except (OSError, ValueError, KeyError) as exc:
            raise IntegrationError("Не удалось обратиться к русской Википедии.") from exc


class SpeechToText:
    def __init__(self, runtime: Path, model_path: str):
        self.runtime = runtime
        self.model_path = model_path
        self.model = None

    def transcribe(self, audio: bytes, language: str) -> str:
        try:
            from faster_whisper import WhisperModel

            if self.model is None:
                self.model = WhisperModel(
                    self.model_path, device="cpu", compute_type="int8",
                    download_root=str(self.runtime / "models"), local_files_only=True,
                )
            with TemporaryDirectory(dir=self.runtime, prefix="voice-") as directory:
                recording = Path(directory) / "recording"
                recording.write_bytes(audio)
                segments, _ = self.model.transcribe(str(recording), language=language, vad_filter=True)
                return " ".join(segment.text.strip() for segment in segments).strip()
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            raise IntegrationError("Распознавание недоступно. Проверьте запись и модель Whisper.") from exc


class TextToSpeech:
    def __init__(self, runtime: Path, model_path: Path):
        self.runtime = runtime
        self.model_path = model_path
        self.model = None

    def synthesize(self, text: str) -> bytes:
        try:
            import torch

            if self.model is None:
                if not self.model_path.is_file():
                    raise FileNotFoundError(self.model_path)
                self.model = torch.package.PackageImporter(str(self.model_path)).load_pickle("tts_models", "model")
                self.model.to(torch.device("cpu"))
            with TemporaryDirectory(dir=self.runtime, prefix="tts-") as directory:
                wav = Path(directory) / "reply.wav"
                output = io.BytesIO()
                with wave.open(output, "wb") as target:
                    for index, part in enumerate(textwrap.wrap(text, width=600)):
                        self.model.save_wav(
                            text=part, speaker="baya", sample_rate=24000, audio_path=str(wav),
                        )
                        with wave.open(str(wav), "rb") as source:
                            if index == 0:
                                target.setparams(source.getparams())
                            target.writeframes(source.readframes(source.getnframes()))
                return output.getvalue()
        except (ImportError, OSError, ValueError, RuntimeError) as exc:
            raise IntegrationError("Озвучивание недоступно. Проверьте модель Silero.") from exc
