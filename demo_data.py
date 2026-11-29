# demo_data.py

DEMO_NOTES = [
    {"id": 101, "text": "Идея для запуска Telegram Mini App: авторизация через initData, быстрый поиск и оффлайн-кэш."},
    {"id": 102, "text": "Чек-лист перед сдачей проекта: проверить адаптив на iOS/Android, закрыть CORS и скрыть /docs."},
    {"id": 103, "text": "Книги по продуктовому маркетингу: «Спроси маму» (Роб Фитцпатрик) — перечитать главу про интервью."}
]

DEMO_TASKS = [
    {"id": 201, "title": "Подготовить демо-стенд Second Brain для заказчика", "status": "done", "deadline": "2026-11-29T18:00"},
    {"id": 202, "title": "Созвон по архитектуре API и интеграции ИИ", "status": "todo", "deadline": "2026-12-01T15:00"},
    {"id": 203, "title": "Обновить портфолио и добавить коммерческие кейсы", "status": "todo", "deadline": None}
]

DEMO_GEO = [
    {"id": 301, "text": "Коворкинг — встреча с клиентом по ТЗ", "lat": 53.9006, "lng": 27.5590},
    {"id": 302, "text": "Бизнес-центр — подписание договора", "lat": 53.9150, "lng": 27.5800}
]

DEMO_LINKS = [
    {"id": 401, "url": "https://core.telegram.org/bots/webapps", "title": "Документация Telegram Mini Apps"},
    {"id": 402, "url": "https://fastapi.tiangolo.com/", "title": "FastAPI — официальное руководство"}
]

DEMO_SUBS = [
    {"id": 501, "title": "Облачный сервер (Render / VPS)", "amount": 25.0, "pay_day": 5},
    {"id": 502, "title": "API нейросетей (OpenRouter)", "amount": 15.0, "pay_day": 18},
    {"id": 503, "title": "Telegram Premium", "amount": 10.0, "pay_day": 24}
]

DEMO_DIARY = [
    {
        "id": 601,
        "mood": "🔥",
        "text": "Запустил безопасный демо-режим для портфолио. Архитектура работает четко.",
        "date_str": "2026-11-29"
    },
    {
        "id": 602,
        "mood": "💡",
        "text": "Проработал структуру воронки для нового заказчика, наметил план разработки MVP.",
        "date_str": "2026-11-28"
    }
]

DEMO_COUNTDOWNS = [
    {"id": 701, "title": "Релиз новой версии продукта", "target_date": "2026-12-15"},
    {"id": 702, "title": "Новый год", "target_date": "2027-01-01"}
]
