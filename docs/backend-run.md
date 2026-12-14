# Генеративный интерфейс · сервер

Бэкенд Дани запускает командный Agent Loop. Analyst готовит запрос в MCP, UI Generator возвращает сообщения A2UI 1.0 из каталога Вадима. Сервер проверяет результат, сохраняет диалог и передаёт интерфейс через SSE. Подключение браузера описано в [контракте интеграции](backend.md).

По умолчанию обе роли работают через детерминированную модель `mock`. Сценарии бюджета, загрузки команды и перелётов доступны без ключа. Для облачного режима задайте `LLM_PROVIDER=aistar` и `AI_STAR_API_KEY` на сервере. Облачному провайдеру передаётся контекст задачи. Поиск перелётов использует демонстрационный каталог в обоих режимах.

В комплекте три документа для проверки интеграции. Для сдачи команда дополняет корпус до 10 документов и 50 содержательных страниц. Поместите документы в `data/docs`, выполните `python -m scripts.run_prototype_cli --ingest` из виртуального окружения и перезапустите сервер. Для переиндексации используйте уникальные имена документов.

## Запуск на Windows

Из корня репозитория в PowerShell с Python 3.13 или 3.14 выполните

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

[Проверка БД](http://localhost:8000/health) · [Схемы API](http://localhost:8000/docs) · [Спецификация](spec.md)

По умолчанию локальная база SQLite создаётся в `forma.sqlite`. Для PostgreSQL задайте `DATABASE_URL` в корневом `.env` перед миграцией. Пример приведён в [.env.example](../.env.example). Для сохранения сессии используйте одно имя хоста в браузере, например localhost для обоих портов.

## Веб-поиск

Для локального демо возьмите ключ в [кабинете Tavily](https://app.tavily.com/) и добавьте в корневой `.env`:

```dotenv
WEB_SEARCH_PROVIDER=tavily
TAVILY_API_KEY=сюда_ключ_Tavily
```

Перезапустите бэкенд. Используется базовый поиск Tavily. При исчерпании лимита приложение сообщит о недоступности поиска. Переключение на платный провайдер выполняется вручную.

В продовом Compose используется SearXNG. Настройка сервиса, переключение на Yandex Search API и проверка описаны в [README](../README.md#веб-поиск).

Для проверки в интерфейсе отправьте «Подбери площадки в Томске для корпоратива на 30 человек». Агент прочитает доступные страницы и покажет подтверждённые варианты со ссылками. Если конкретная характеристика площадки не опубликована, её можно уточнить у площадки.

## Запуск через Docker Compose

Скопируйте `.env.example` в `.env`, задайте случайный буквенно-цифровой POSTGRES_PASSWORD и выполните `docker compose up --build`. Compose запускает PostgreSQL 18 и API с агентами, применяет миграции после готовности БД. Том pgdata хранит историю и профиль, source_versions — версии процитированных документов. При изменении корпуса пересоберите образ. Для отдельного MCP-сервиса предусмотрен TEAM_MCP_URL, для внешнего Agent Loop — AGENT_URL.

## Проверка без модели

После получения сессии можно проверить запись предпочтения из второго окна PowerShell.

```powershell
$base = 'http://localhost:8000'
$session = Invoke-RestMethod "$base/api/session" -SessionVariable browser
$headers = @{ Origin = 'http://localhost:3000'; 'X-CSRF-Token' = $session.csrf }
$post = @{ Method = 'Post'; WebSession = $browser; Headers = $headers; ContentType = 'application/json' }
$pending = Invoke-RestMethod "$base/api/actions" @post -Body '{"kind":"save_memory","category":"study","value":"20 min"}'
$pending
```

После просмотра предложения для его принятия выполните

```powershell
$decision = @{ id = $pending.id; choice = 'approve' } | ConvertTo-Json
Invoke-RestMethod "$base/api/decision" @post -Body $decision
Invoke-RestMethod "$base/api/memory" -WebSession $browser
```

Для отказа используйте `reject`. Запросы записи проверяют Origin, тип JSON, cookie и заголовок X-CSRF-Token.

## Тесты

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\ruff.exe check backend
```

По умолчанию тесты создают временные базы SQLite. Для проверки PostgreSQL подготовьте отдельную тестовую базу, задайте одинаковые DATABASE_URL и TEST_DATABASE_URL, примените миграции и запустите pytest. Тесты создают синтетические профили и не обращаются к платному API. Контракт Agent Loop проверяется в том числе через локальный HTTP-сервер.

## Границы запуска

Один процесс Uvicorn обслуживает активные генерации, отмену и повторное подключение к SSE. Завершённые события доступны до 10 минут в памяти процесса. После перезапуска клиент читает диалоги и действующие предложения из БД. Анонимный профиль доступен по HttpOnly-cookie 90 дней, очистка cookie создаст новый профиль. Для HTTPS выставьте SECURE_COOKIE=true. Для запуска нескольких воркеров потребуется общее хранилище активных задач и событий.

Технические события выводятся в stdout в формате JSON Lines. Для отчёта сохраните поток в файл и выполните `Get-Content events.log | .\.venv\Scripts\python.exe -m backend.report`. Отчёт показывает серверное время, число повторов и оценку расходов по предоставленным счётчиками модели данным. Тарифы за миллион входных и выходных токенов и код валюты задаются в окружении. При отсутствии данных стоимость остаётся неизвестной.
