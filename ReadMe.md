# JoyBot

Бот в Telegram, который каждый день спрашивает "Радость дня", сохраняет ответы и выдаёт их по фильтрам.

## Запустить всё
.\tools\nssm.exe start JoyProxy
.\tools\nssm.exe start JoyWatcher

## Выключить всё
.\tools\nssm.exe stop JoyWatcher
.\tools\nssm.exe stop JoyProxy

## Перезапустить всё
.\tools\nssm.exe restart JoyProxy
Start-Sleep 5
.\tools\nssm.exe restart JoyWatcher

## Перезапустить только бота/вотчер
.\tools\nssm.exe restart JoyWatcher

## Архитектура
- app/config: настройки из .env
- app/db: модели + подключение
- app/repositories: доступ к данным (SQLAlchemy)
- app/services: бизнес-логика (не зависит от aiogram)
- app/scheduler: расписание ежедневного вопроса
- app/bot: клавиатуры, состояния, обработчики (UI слой)

## Расширение
Новые сущности/фичи добавляются через:
- новую модель (db/models.py)
- repo interface + implementation (repositories/)
- service (services/)
- UI handlers (bot/handlers/)


# Proxy
## 1. Установка сервиса
nssm.exe install JoyProxy "C:\JoyOfThisDay\vpn\sing-box.exe"

nssm.exe set JoyProxy AppParameters "run -c C:\JoyOfThisDay\vpn\config.json"
nssm.exe set JoyProxy AppDirectory "C:\JoyOfThisDay\vpn"

nssm.exe set JoyProxy AppStdout C:\JoyOfThisDay\logs\sing-box.out.log
nssm.exe set JoyProxy AppStderr C:\JoyOfThisDay\logs\sing-box.err.log

sc.exe config JoyProxy start= auto

## 2. УПРАВЛЕНИЕ (самое полезное)
Запуск
Start-Service JoyProxy
Остановка
Stop-Service JoyProxy
Перезапуск
Restart-Service JoyProxy
Проверка
Get-Service JoyProxy

## 🔍 3. ПРОВЕРКА, ЧТО ПРОКСИ ЖИВ
netstat -an | findstr 1080

Если есть:

127.0.0.1:1080 LISTENING

→ всё ок

## 📜 4. ЛОГИ (когда всё пошло по одному месту)
Get-Content C:\JoyOfThisDay\logs\sing-box.err.log -Tail 50

или

Get-Content C:\JoyOfThisDay\logs\sing-box.out.log -Tail 50

## 🧩 5. КАК ПОДКЛЮЧАТЬ В ПРОЕКТАХ
🐍 Python (aiogram)
from aiogram.client.session.aiohttp import AiohttpSession

session = AiohttpSession(proxy="socks5://127.0.0.1:1080")
🐍 requests
proxies = {
    "http": "socks5h://127.0.0.1:1080",
    "https": "socks5h://127.0.0.1:1080",
}
🌍 .env (лучший вариант)
TG_PROXY_URL=socks5://127.0.0.1:1080

И использовать в коде:

proxy = os.getenv("TG_PROXY_URL")

## 🔁 6. ПЕРЕИСПОЛЬЗОВАНИЕ В ДРУГИХ ПРОЕКТАХ

Ты НЕ ставишь новый VPN каждый раз.

Ты:

Один раз поднимаешь JoyProxy

В любом проекте пишешь:

socks5://127.0.0.1:1080
Всё работает
## 🔄 7. СМЕНА СЕРВЕРА (новый ключ)

Если тебе дали новый vless://:

открываешь config.json
меняешь:
server
uuid
ключи reality
применяешь:
Restart-Service JoyProxy

## 🧨 9. КАК УДАЛИТЬ ВСЁ ЭТО

Если вдруг захочешь “вернуться к нормальной жизни”:

Stop-Service JoyProxy
sc.exe delete JoyProxy

И удалить папку vpn