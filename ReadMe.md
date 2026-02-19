# JoyBot

Бот в Telegram, который каждый день спрашивает "Радость дня", сохраняет ответы и выдаёт их по фильтрам.

## Запуск
1) Создать `.env` по примеру `.env.example`
2) Установить зависимости:
   pip install -r requirements.txt
3) Запуск:
   python main.py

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
