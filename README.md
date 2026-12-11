# Generative Dynamic UI

[Бэкенд: запуск, настройки и тесты](docs/backend-run.md) · [Интеграция с фронтендом](docs/backend.md) · [Спецификация (SDD)](docs/spec.md)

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
│   ├── token_budget.py         # Контроль лимитов вызовов и токенов на сборку
│   ├── context_builder.py      # Сборка контекста в рамках остатка токенного бюджета
│   ├── security.py             # XML-изоляция <untrusted_data> и защита от prompt injection
│   └── prompts/                # Системные промпты Analyst и UI Generator
├── mcp_server/
│   └── server.py               # MCP-сервер (Streamable HTTP): search_docs и get_doc_excerpt
├── rag/                        # Индексация документов (PDF/MD/TXT) и векторный поиск
├── tools/                      # Белый список read-only инструментов (в т.ч. search_flights)
├── backend/                    # FastAPI-сервер, SQLAlchemy/Alembic, сессии, память, SSE и адаптеры
├── frontend/                   # Веб-приложение на Next.js + TypeScript + A2UI-рендерер
├── shared/a2ui/                # Единый каталог компонентов A2UI 1.0, JSON Schema и примеры
├── data/docs/                  # База знаний для RAG (бюджеты, нагрузка команды, авиатарифы)
├── scripts/
│   ├── run_prototype_cli.py    # Автономный CLI-раннер (--ingest, --query, --out, --html)
│   └── preview_a2ui.py         # Локальный интерактивный HTML-предпросмотр A2UI 1.0
├── tests/ai/                   # Тесты AI, RAG, MCP, бюджета токенов и защиты от инъекций
├── backend/tests/              # Интеграционные тесты FastAPI, БД, SSE и контрактов A2UI
├── docker-compose.yml          # PostgreSQL 18 + MCP + Backend
├── environment.yml             # Conda-окружение (Python 3.12)
├── requirements.txt            # Базовые Python-зависимости AI/RAG/MCP
└── pyproject.toml              # Конфигурация пакета и pytest
```

## Быстрый старт (локальный запуск всех сервисов)

### 1. Окружение и зависимости

Через Conda (Python 3.12):
```powershell
conda env create -f environment.yml
conda activate gen-ui
pip install -r backend/requirements-dev.txt
```
Для фронтенда (`frontend/`) нужен **Node.js 22+** (можно поставить прямо в то же conda-окружение: `conda install -n gen-ui -c conda-forge nodejs=22 -y`).

### 2. Конфигурация (`.env`)

Скопируйте `.env.example` в `.env`:
```powershell
Copy-Item .env.example .env
```
Основные параметры в `.env`:
- `LLM_PROVIDER=mock` — режим по умолчанию без траты квоты; для живого DeepSeek через AI STAR задайте `LLM_PROVIDER="aistar"` и `AI_STAR_API_KEY`.
- `MAX_INPUT_TOKENS` / `MAX_OUTPUT_TOKENS` — по умолчанию в `.env.example` стоят `6000` / `2400`; для сложных многокомпонентных дашбордов с 1 автоповтором рекомендуется выставить `MAX_INPUT_TOKENS=8000` и `MAX_OUTPUT_TOKENS=4500`.
- `TEAM_MCP_URL` — если пусто, бэкенд поднимает MCP внутри процесса; чтобы направить его в отдельный запущенный MCP-сервер, укажите `http://127.0.0.1:8001/mcp`.
- `DATABASE_URL` — если пусто, используется локальный SQLite (`forma.sqlite`).

### 3. Миграции БД и индексация RAG

Из корня репозитория:
```powershell
python -m alembic upgrade head
python scripts/run_prototype_cli.py --ingest
```

### 4. Запуск приложения (в 3 терминалах из корня проекта)

1. **MCP-сервер (порт 8001):**
   ```powershell
   python -m mcp_server.server
   ```
2. **Backend FastAPI (порт 8000):**
   ```powershell
   python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
   ```
   Проверка: `http://localhost:8000/health` и Swagger `http://localhost:8000/docs`.
3. **Frontend Next.js (порт 3000):**
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   Открыть в браузере: `http://localhost:3000`.

### 5. Автономный CLI и HTML-предпросмотр (без фронтенда)

```powershell
python scripts/run_prototype_cli.py --query "Спланируй бюджет корпоратива на 30 человек до 150000 рублей" --html
```

## Тестирование

Все автотесты используют моки LLM и не расходуют квоту AI STAR:
```powershell
python -m pytest -v
python -m alembic check
```
