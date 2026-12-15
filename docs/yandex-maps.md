# Яндекс Карты в Forma

1. В [кабинете разработчика](https://developer.tech.yandex.ru/) подключи JavaScript API Яндекс Карт. Проверь условия использования для проекта. Ограничь ключ по HTTP Referer доменом `forma.212-193-164-87.sslip.io`. Браузерный ключ виден пользователям. Не используй ключ Яндекс Поиска.
2. После деплоя на VPS в `/opt/dgi/.env` добавь строку `YANDEX_MAPS_JS_KEY=значение_ключа`.
3. Проверь `/opt/dgi/compose.yaml`. Деплой доставляет только образ. Если переменной ещё нет, добавь в `services.app.environment` на уровне DATABASE_URL строку `YANDEX_MAPS_JS_KEY: ${YANDEX_MAPS_JS_KEY:-}`. Остальные настройки сохрани.
4. Вне активного деплоя пересоздай только app, используя текущую версию.

```bash
cd /opt/dgi
export DGI_IMAGE="dgi:$(cat current)"
docker compose config --quiet && docker compose up -d --no-deps --wait app
docker compose exec -T app sh -c 'test -n "$YANDEX_MAPS_JS_KEY" && echo OK'
```

5. Обнови страницу, открой маршрут с двумя городами. Проверь логотип Яндекса, линию, выбор по метке и кнопке. Если остался Leaflet, проверь в браузере запрос api-maps.yandex.ru, ограничения домена и активацию ключа. Не пересылай URL с ключом.

Для возврата к Leaflet очисти значение в .env и повтори шаг 4.
