# JoyBot

Бот в Telegram, который каждый день спрашивает "Радость дня", сохраняет ответы и выдаёт их по фильтрам.

## Как бот работает из России

Telegram (`api.telegram.org`) в России заблокирован напрямую, поэтому все запросы
к Bot API (и отправка сообщений, и получение обновлений) идут через прокси —
Cloudflare Worker (`broad-flower-22fb`), который просто перебрасывает запросы на
`api.telegram.org`. Адрес воркера задаётся в `.env` через `CF_WORKER_URL`
(по умолчанию используется текущий рабочий воркер, см. `app/config/settings.py`).

Бот работает в режиме **long polling** (а не webhook): он сам постоянно
опрашивает Telegram через воркер. Это значит, что **никакой Cloudflare Tunnel
и никакой входящий трафик серверу не нужны** — раньше именно тоннель был
главным источником поломок: бесплатная ссылка Quick Tunnel меняется при
каждом перезапуске сервера, и бот переставал получать сообщения, пока кто-то
вручную не обновлял адрес в коде воркера. В режиме polling эта проблема
устранена в принципе.

Если нужно сменить прокси-воркер — правьте `.env`, код трогать не надо.

## Первая установка на сервере (Windows)

1. Положите `tools\nssm.exe` (скачать на https://nssm.cc/download, взять nssm.exe
   из папки `win64`).
2. Запустите `install_and_run.bat` от имени администратора.

Скрипт сам: создаст `.venv`, поставит зависимости, при первом запуске создаст
`.env` из `.env.example` (нужно будет заполнить `BOT_TOKEN`/`ADMIN_CHAT_ID` и
запустить `.bat` ещё раз), зарегистрирует `scripts\watcher.py` как службу
Windows `JoyWatcher` с автозапуском при загрузке сервера и авто-перезапуском,
если сам процесс вотчера упадёт — и запустит её.

Повторный запуск `install_and_run.bat` (например, после `git pull`) безопасно
обновит venv/зависимости и перезапустит службу с новым кодом.

## Управление службой
```
tools\nssm.exe start JoyWatcher
tools\nssm.exe stop JoyWatcher
tools\nssm.exe restart JoyWatcher
tools\nssm.exe status JoyWatcher
```

Обратите внимание: если сам **бот** (не вотчер) упадёт, вотчер шлёт алерт в
Telegram, но намеренно не перезапускает бота сам — это защита от crash-loop.
Перезапуск в этом случае — `tools\nssm.exe restart JoyWatcher`.

## .env
См. `.env.example` — скопируйте в `.env` и заполните:
```
BOT_TOKEN=...
ADMIN_CHAT_ID=...
CF_WORKER_URL=https://broad-flower-22fb.ogilko-019283.workers.dev
CF_PROXY_URL=https://broad-flower-22fb.ogilko-019283.workers.dev
```
`CF_WORKER_URL` читает бот (`app/main.py` / `app/config/settings.py`),
`CF_PROXY_URL` — вотчер (`scripts/watcher.py`) для своих алертов. Держите их
одинаковыми. Переменная `TUNNEL_URL` нигде в коде не используется (бот
работает через long polling, туннель не нужен) — её можно не заводить.

## Структура проекта
- `app/main.py` — точка входа бота (`python -m app.main`)
- `app/config`: настройки из .env
- `app/db`: модели + подключение
- `app/repositories`: доступ к данным (SQLAlchemy)
- `app/services`: бизнес-логика (не зависит от aiogram)
- `app/scheduler`: расписание ежедневного вопроса
- `app/bot`: клавиатуры, состояния, обработчики (UI слой)
- `scripts/watcher.py`: следит за процессом бота, перезапускает и шлёт алерты
  в Telegram (тоже через Cloudflare Worker, см. `DEFAULT_CF_WORKER_URL` /
  `CF_PROXY_URL`)
- `tools/nssm.exe`: менеджер служб Windows (не в репозитории, кладётся руками)
- `install_and_run.bat`: установка/обновление venv + регистрация автозапуска
- `run/`: pid-файлы вотчера и бота (создаётся автоматически)
- `logs/`: логи вотчера, бота и службы (создаётся автоматически)
- `data/`: sqlite-база (создаётся автоматически)

## Расширение
Новые сущности/фичи добавляются через:
- новую модель (db/models.py)
- repo interface + implementation (repositories/)
- service (services/)
- UI handlers (bot/handlers/)
