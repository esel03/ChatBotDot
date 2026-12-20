# Голосовой блокнот

Личный голосовой бот для поиска в русской Википедии, сводок по истории и записи событий. React и FastAPI работают с одного адреса. Codex CLI отвечает за текстовую обработку, faster-whisper распознаёт речь, Silero озвучивает ответ, SQLite хранит состояние.

## Контракты

| Модуль | Вход | Результат |
| --- | --- | --- |
| Запись | Реплика с микрофона | Аудио в формате браузера |
| Распознавание | Аудиобайты и язык | Расшифровка |
| Настройка | Описание роли | Структурированный профиль |
| Codex CLI | Профиль, реплика и контекст | Действие или текст ответа |
| Поиск | Запрос | Заголовки, ссылки и отрывки |
| SQLite | Завершённая реплика и её действие | Атомарная запись |
| Синтез | Текст | WAV |

| HTTP | Назначение |
| --- | --- |
| GET `/api/health` | Проверка HTTP-сервера |
| GET `/api/turns` | Последние реплики |
| POST `/api/turns` | Multipart с `request_id` (UUID) и одним полем `audio` до 10 МБ или `text`. Повтор UUID возвращает сохранённый результат |
| GET `/api/turns/{id}/audio` | WAV для существующей реплики |
| GET `/api/events` | Пользовательские записи с датами и связями |
| GET, PUT `/api/profile` | Текущая роль или её обновление по JSON `{"description":"…"}` |

## Локальный запуск

Нужны Python 3.12, `uv`, Node.js и авторизованный Codex CLI. Команды выполняются из корня проекта.

~~~bash
uv venv .venv
uv pip install --python .venv/bin/python -r backend/requirements-voice.txt
uv pip install --python .venv/bin/python --index https://download.pytorch.org/whl/cpu 'torch==2.8.0+cpu'
npm --prefix frontend install
npm --prefix frontend run build
~~~

Скачайте официальные модели. По умолчанию обе загружаются с диска при первой реплике.

~~~bash
mkdir -p data/models
HF_HUB_DISABLE_XET=1 .venv/bin/hf download Systran/faster-whisper-small config.json model.bin tokenizer.json vocabulary.txt --cache-dir data/models
curl -fL https://models.silero.ai/models/tts/ru/v4_ru.pt -o data/models/v4_ru.pt
codex login status
.venv/bin/python -m unittest backend.test_service
.venv/bin/uvicorn backend.main:create_app --factory --host 127.0.0.1 --port 3000
~~~

Откройте `http://127.0.0.1:3000` на машине, где запущен сервер. Если сервер работает в Codex Cloud, для доступа с iPhone настройте приватное HTTP Preview на `3000`. Для превью требуется прослушивание на `0.0.0.0` и `VOICE_ACCESS_TOKEN` со случайным значением. Его можно ввести в настройках бота. Для localhost ключ можно оставить пустым.

SQLite хранится в `data/voice.sqlite3`. Путь можно переопределить через `VOICE_DATA_DIR`. Для переноса используйте SQLite Backup API или `.backup`, чтобы учесть WAL. Запускайте один процесс Uvicorn, пока координация реплик выполняется внутри процесса.
