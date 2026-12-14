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

## Веб-поиск

Agent Loop запускает веб-поиск, когда для ответа нужны актуальные внешние факты. Бэкенд получает ссылки, читает до пяти доступных страниц и показывает выдержки со ссылками. Если страницы найдены, но серверу не удалось их прочитать, ссылки из выдачи показаны отдельно с пометкой «Не проверены». Для планов агент выполняет два варианта запроса и проверяет прочитанные страницы перед сборкой холста. При нулевом бюджете требуется явное подтверждение бесплатного доступа. Если подходящих вариантов нет, приложение показывает статус и сохраняет текущий холст.

### Прод на REG Cloud — SearXNG

1. Установите релиз приложения с поддержкой SearXNG. Разместите `deploy/compose.yaml` на VPS как `/opt/dgi/compose.yaml`, а `deploy/searxng/settings.yml` как `/opt/dgi/searxng/settings.yml`. Текущий скрипт выпуска передаёт на VPS образ приложения. Серверный Compose и настройки SearXNG обновляются отдельно.
2. В `/opt/dgi/.env` задайте параметры ниже. Для `SEARXNG_SECRET` сгенерируйте отдельное случайное значение командой `openssl rand -hex 32`.

   ```dotenv
   COMPOSE_PROFILES=searxng
   WEB_SEARCH_PROVIDER=searxng
   SEARXNG_BASE_URL=http://searxng:8080
   SEARXNG_SECRET=вставьте_случайное_значение
   ```

3. Примените конфигурацию на сервере:

   ```bash
   cd /opt/dgi
   export DGI_IMAGE="$(cat current)"
   docker compose config --quiet && docker compose up -d --wait --wait-timeout 160
   ```

У SearXNG включена выдача JSON и назначен один внешний поисковик — веб-поиск Яндекса. Docker не публикует порт SearXNG на хосте. Если у команды уже есть собственный экземпляр с включённым JSON, укажите его базовый URL в `SEARXNG_BASE_URL` и оставьте профиль `searxng` выключенным. [Документация SearXNG](https://docs.searxng.org/dev/search_api.html)

Для проверки в интерфейсе отправьте «Подбери площадки в Томске для корпоратива на 30 человек». Проверьте, что агент показывает варианты со ссылками на прочитанные страницы. Проверка `/health` подтверждает доступность приложения, а запрос проверяет поисковый маршрут. Если внешний поиск ограничил запросы от SearXNG, приложение сообщает о сбое, и можно переключить провайдера.

Если поиск находит ссылки, а бэкенд сообщает, что страницы недоступны, проверьте DNS и исходящий HTTP(S) с хоста приложения. Бэкенд отклоняет адреса, которые разрешаются в приватные или служебные IP. Это влияет и на среды с DNS-прокси, которые возвращают служебные адреса для публичных сайтов.

### Резервный вариант для прода — Yandex Search API

В `/opt/dgi/.env` задайте:

```dotenv
COMPOSE_PROFILES=
WEB_SEARCH_PROVIDER=yandex
YANDEX_SEARCH_API_KEY=вставьте_API_ключ
YANDEX_SEARCH_FOLDER_ID=вставьте_ID_каталога
```

Примените конфигурацию командой выше. После проверки Яндекса прежний контейнер можно остановить командой `docker compose --profile searxng stop searxng`. Переключение ручное. Для доступа нужен сервисный аккаунт с ролью `search-api.webSearch.user` и ключ с областью действия `yc.search-api.execute`. [Настройка Yandex Search API](https://aistudio.yandex.ru/ru/docs/search-api/operations/web-search-sync)

### Локальное демо — Tavily

Добавьте в корневой `.env` `WEB_SEARCH_PROVIDER=tavily` и `TAVILY_API_KEY`, затем перезапустите бэкенд. Для локального SearXNG можно указать `WEB_SEARCH_PROVIDER=searxng` и базовый URL своего экземпляра. [Кабинет Tavily](https://app.tavily.com/)

Если VPN возвращает служебные адреса для публичных сайтов, включите `WEB_PAGE_DNS=google` в окружении локального бэкенда и перезапустите его. Бэкенд передаёт Google Public DNS только доменные имена найденных страниц. Он проверяет публичность полученных адресов и использует их для соединения с проверкой TLS. Трафик по-прежнему маршрутизируется по настройкам ОС и VPN. По умолчанию действует `WEB_PAGE_DNS=system`.

### Данные поисковых запросов

На сервер SearXNG уходит поисковая фраза, которую сформировал Analyst. SearXNG передаёт её своему внешнему поисковику. Сейчас исключение личных деталей задано в промпте. Перед использованием с персональными данными проверьте весь маршрут обработки, включая провайдера LLM, и определите, какие поля допустимо передавать поисковику. [Как SearXNG передаёт запросы](https://docs.searxng.org/dev/search_api.html#parameters)

## Тестирование

Все автотесты используют моки LLM и не расходуют квоту AI STAR:
```powershell
python -m pytest -v
python -m alembic check
```
