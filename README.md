# Generative Dynamic UI — AI, RAG и MCP

[Бэкенд: запуск, настройки и тесты](docs/backend-run.md) · [Интеграция с фронтендом](docs/backend.md)

Универсальный движок генерации интерактивных графических интерфейсов в формате **A2UI 1.0** под произвольные пользовательские задачи (планирование бюджета, балансировка нагрузки команды, сравнение вариантов, подбор перелётов и др.).

## Структура репозитория

```text
├── ai_engine/                  # Ядро агентов, бюджет токенов, безопасность и валидатор A2UI 1.0
│   ├── agent_loop.py           # Управляемый async-пайплайн (Analyst -> MCP/Tools -> UI Generator)
│   ├── analyst.py              # Агент анализа задачи и извлечения параметров
│   ├── ui_generator.py         # Агент генерации A2UI 1.0 дашбордов
│   ├── a2ui_validator.py       # Валидатор JSON Schema (spec + catalog), XSS и цитат RAG
│   ├── catalog.py              # Загрузчик и сабсет-селектор на базе shared/a2ui/catalog.json
│   ├── llm_client.py           # MockLLMClient (по умолч.) и AIStarLLMClient (DeepSeek)
│   ├── token_budget.py         # Контроль лимитов вызовов (≤3) и токенов (≤6000 in / ≤2400 out)
│   ├── context_builder.py      # Сборка контекста в рамках остатка токенного бюджета
│   ├── security.py             # XML-изоляция <untrusted_data> и защита от prompt injection
│   └── prompts/                # Системные промпты Analyst и UI Generator
├── mcp_server/
│   └── server.py               # MCP-сервер (Streamable HTTP): search_docs и get_doc_excerpt
├── rag/                        # Индексация документов и векторный поиск
│   ├── ingest.py               # Парсинг Markdown / TXT / PDF (PyMuPDF) с привязкой к странице/разделу
│   ├── chunker.py              # Разбиение (~400 токенов, 15% overlap)
│   ├── embedder.py             # Интерфейс эмбеддера (локальный + хук под Qwen3-Embedding-0.6B)
│   └── retriever.py            # Векторный поиск (локальный numpy-индекс; готов под pgvector)
├── tools/
│   ├── flights.py              # Адаптер search_flights (демо-каталог с маркировкой is_demo=True)
│   └── registry.py             # Белый список read-only инструментов с таймаутами
├── shared/a2ui/                # Единый каталог компонентов A2UI 1.0, JSON Schema и примеры
├── data/docs/                  # База знаний для RAG (бюджеты, нагрузка команды, авиатарифы)
├── scripts/
│   ├── run_prototype_cli.py    # Автономный CLI-раннер (--ingest, --query, --out, --html)
│   └── preview_a2ui.py         # Локальный интерактивный HTML-предпросмотр A2UI 1.0
├── tests/ai/                   # Автотесты (валидатор, бюджет, RAG/MCP, инъекции, домены)
├── docs/spec.md                # Software Design Document (SDD)
├── environment.yml             # Conda-окружение (Python 3.12)
├── requirements.txt            # Python-зависимости
└── pyproject.toml              # Конфигурация пакета и pytest
```

## Быстрый старт

### 1. Окружение и зависимости

Через Conda (рекомендуется, Python 3.12):
```powershell
conda env create -f environment.yml
conda activate gen-ui
```
Или через `pip`:
```powershell
pip install -e ".[dev]"
```

### 2. Конфигурация (`.env`)

Скопируйте `.env.example` в `.env`:
```powershell
Copy-Item .env.example .env
```
- `LLM_PROVIDER=mock` — режим по умолчанию (0 токенов, детерминированные ответы для разработки и CI).
- `LLM_PROVIDER=aistar` — живой DeepSeek (`deepseek-v4.1-flash-1017` через `https://ai.starimg.ru/v1`, требуется `AI_STAR_API_KEY` в `.env`).

### 3. Индексация RAG и автотесты

```powershell
# Построить локальный индекс из data/docs/
python scripts/run_prototype_cli.py --ingest

# Запустить все тесты (используют MockLLMClient, лимиты не тратятся)
python -m pytest tests/ai -v
```

### 4. Запуск CLI и HTML-предпросмотра

```powershell
# Сборка интерфейса + интерактивный предпросмотр в браузере (data/preview.html)
python scripts/run_prototype_cli.py --query "Спланируй бюджет корпоратива на 30 человек до 150000 рублей" --html

# Сохранение массива A2UI 1.0 сообщений для передачи на фронтенд
python scripts/run_prototype_cli.py --query "Распредели 8 задач между 4 разработчиками" --out data/ui_out.json
```

### 5. Запуск MCP-сервера

```powershell
python -m mcp_server.server
```
Поднимает MCP-сервер по `Streamable HTTP` (по умолчанию `127.0.0.1:8001`) с read-only инструментами `search_docs` и `get_doc_excerpt`.

## Интеграция с Backend (FastAPI / SSE)

Точка входа для серверной обёртки — асинхронный генератор `run_agent_loop` в [ai_engine/agent_loop.py](ai_engine/agent_loop.py):
- **Вход:** `AgentRequest(session_id, user_id, query, preferences, current_ui_spec, current_data_model, params_version)`
- **Выход:** поток `AgentEvent` (`status`, `analysis`, `sources`, `tool_result`, `a2ui_spec`, `usage`, `error`, `done`) с единым `trace_id` и поддержкой отмены через `cancel_event: asyncio.Event`.
