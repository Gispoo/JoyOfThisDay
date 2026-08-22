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

## Запустить всё
.\tools\nssm.exe start JoyWatcher

## Выключить всё
.\tools\nssm.exe stop JoyWatcher

## Перезапустить бота/вотчер
.\tools\nssm.exe restart JoyWatcher

## .env
```
BOT_TOKEN=...
ADMIN_CHAT_ID=...
CF_WORKER_URL=https://broad-flower-22fb.ogilko-019283.workers.dev
```

## Архитектура
- app/config: настройки из .env
- app/db: модели + подключение
- app/repositories: доступ к данным (SQLAlchemy)
- app/services: бизнес-логика (не зависит от aiogram)
- app/scheduler: расписание ежедневного вопроса
- app/bot: клавиатуры, состояния, обработчики (UI слой)
- watcher.py: следит за процессом бота, перезапускает и шлёт алерты в Telegram
  (тоже через Cloudflare Worker, см. `DEFAULT_CF_WORKER_URL` / `CF_PROXY_URL`)

## Расширение
Новые сущности/фичи добавляются через:
- новую модель (db/models.py)
- repo interface + implementation (repositories/)
- service (services/)
- UI handlers (bot/handlers/)
