# Разработка и устройство JobFlow

Здесь собраны технические подробности: стек, установка, сбор из Telegram, API, проверка и развёртывание. Обзор интерфейса со скриншотами — в [README](../README.md).

Все пути и команды ниже указаны относительно корня репозитория, если не сказано иначе.

## Стек

| Слой | Технологии |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic v2, asyncpg/psycopg, SQLite для разработки и тестов |
| Telegram и очередь | Telethon, ARQ, Redis, filelock |
| Обработка | rapidfuzz, BeautifulSoup4, httpx, cryptography (Fernet), PyJWT, argon2 |
| Frontend | React 18, TypeScript, Vite 6, TanStack Query/Table, React Router 7, Tailwind CSS 3, lucide-react, Vitest + Testing Library |
| Desktop | Tauri 2 (Rust), WebView2 |
| Инфраструктура | Docker Compose, nginx, PostgreSQL 16, Redis 7 |

## Структура

```text
backend/
  app/
    api/            FastAPI-роутеры (auth, jobs, sources, discovery, keywords, statistics, parser, admin), WebSocket, deps
    core/           конфигурация, безопасность (JWT, argon2, Fernet), логирование с маскировкой секретов, rate limit
    db/             SQLAlchemy-модели (users, sources, source_candidates, messages, jobs, job_sources,
                    keywords, keyword_groups, search_queries, parser_logs, collector_state, ...) и сессии
    engines/        parser, keywords, dedup, salary, discovery, telegram (auth_service, collector, gateway, lock, state)
    services/       runtime (фабрики движков, discovery search), ws_manager (pub/sub)
    schemas/        Pydantic-схемы API
    worker/         ARQ WorkerSettings (run_collector, heartbeat), local_collector
    main.py         create_app, lifespan, ensure_admin_user
  alembic/          env.py и миграции
  tests/            pytest (unit, API и интеграционный e2e)
frontend/
  src/
    pages/          Login, Dashboard, Jobs, Sources, Discovery, Keywords, Analytics, Monitoring, Settings, AdminUsers
    components/     ui (Button, Input, Card, Modal, Badge...), layout/AppShell, ConfirmDialog
    hooks/          useAuth, theme
    lib/            api.ts (typed client + refresh), ws.ts, desktop.ts, format.ts
    test/           Vitest-тесты страниц и хелперов
desktop/            Tauri 2 (src-tauri) + package.json
docker/             backend.Dockerfile, worker.Dockerfile, frontend.Dockerfile, nginx.conf, backend-entrypoint.sh
scripts/            bootstrap.ps1, run-local.ps1, backup.ps1, restore.ps1, init_admin.py
deploy/             README.md (Tailscale/VPS), SECURITY.md, jobagg.service, env.production.example
docker-compose.yml, docker-compose.dev.yml, .env.production.example, .env.development.example
docs/screenshots/   скриншоты интерфейса
```

## Быстрый старт через Docker

Нужны Docker Desktop (Windows) или Docker Engine с Compose v2 и PowerShell 5.1+.

```powershell
# из корня репозитория
.\scripts\bootstrap.ps1

# если порт 8080 занят:
.\scripts\bootstrap.ps1 -FrontendPort 8088
```

Скрипт создаёт `.env` из `.env.production.example`, генерирует `POSTGRES_PASSWORD`, `JWT_SECRET`, `APP_ENCRYPTION_KEY` (Fernet) и `ADMIN_PASSWORD`, собирает и запускает стек, ждёт `/api/health` и создаёт администратора. Пароль администратора хранится в `.env`; показать его можно флагом `-ShowAdminPassword`. Другие флаги: `-AdminEmail you@example.com`, `-NoBuild`, `-WaitSeconds 300`.

После запуска:

- интерфейс: `http://127.0.0.1:8080` (или указанный порт), вход под `ADMIN_EMAIL` / `ADMIN_PASSWORD` из `.env`;
- health: `http://127.0.0.1:<port>/api/health` через nginx;
- наружу опубликован только порт фронтенда на `127.0.0.1`, PostgreSQL и Redis доступны только внутри Docker-сетей.

### Доступ и роли

- [Как подключить Google, Telegram и отправку кодов по почте](registration.md). Каждый способ включается отдельно через `.env`. Пока они выключены, существующие пользователи могут входить по паролю.
- После подтверждения пользователь сразу получает доступ к вакансиям. Владельцы старых заявок со статусом `pending` могут повторить регистрацию с тем же адресом и подтвердить его кодом. Блокировки сохраняются.
- Обычный пользователь видит только вкладку **Вакансии**: источники, вакансии и статистика администратора доступны ему для чтения, а изменения возвращают `403`. Избранное у каждого пользователя своё.
- Источники, ключевые слова, Discovery, Parser и Telegram-настройки доступны только роли `admin`.

Состав стека (`docker-compose.yml`, имя проекта `jobagg`): `postgres`, `redis`, `backend` (FastAPI, миграции при старте), `worker` (ARQ + Collector), `frontend` (nginx + SPA + прокси `/api`, `/api/ws`). Тома: `postgres_data`, `redis_data`, `telegram_sessions`, `application_data`. Подробнее — [развёртывание](../deploy/README.md).

```powershell
docker compose ps
docker compose logs -f backend worker
docker compose up -d --build
docker compose down                 # данные в volumes сохраняются
docker compose down -v              # удаляет volumes: БД, сессии и ключи
```

## Локальная разработка (Windows)

Нужны Python 3.12, Node.js 20+ с pnpm и, при желании, Docker для PostgreSQL/Redis.

```powershell
# backend
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
Copy-Item ..\.env.development.example .env
cd ..

# frontend
cd frontend
pnpm install
pnpm approve-builds --all
cd ..

# SQLite + uvicorn(8000) + локальный Collector + Vite(5173)
.\scripts\run-local.ps1

# PostgreSQL/Redis в Docker (127.0.0.1:55432 / 56379)
.\scripts\run-local.ps1 -Database postgres -DevInfra
```

Полезные команды из `backend/`:

- API: `.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000`
- миграции: `.venv\Scripts\python.exe -m alembic upgrade head`
- администратор: `.venv\Scripts\python.exe ..\scripts\init_admin.py`
- локальный коллектор: `.venv\Scripts\python.exe -m app.worker.local_collector`
- ARQ worker (нужен Redis): `.venv\Scripts\python.exe -m arq app.worker.worker.WorkerSettings`

Без `DATABASE_URL` используется SQLite `backend/data/jobagg.local.db`, без `REDIS_URL` ARQ-очередь отключена. Swagger UI: `http://127.0.0.1:8000/api/docs`.

## Подключение Telegram и автосбор

1. Для первого запуска задайте в серверном файле `.env` параметры `TELEGRAM_API_ID` и `TELEGRAM_API_HASH` приложения с https://my.telegram.org/apps и перезапустите API. Если параметры уже сохранены при входе по телефону, JobFlow использует их автоматически. Параметры окружения имеют приоритет.
2. Войдите как администратор и откройте **Настройки → Telegram-аккаунт → Подключить по QR-коду**. В Telegram на телефоне откройте **Настройки → Устройства → Подключить устройство**. При необходимости введите облачный пароль. На том же телефоне можно выбрать вход по номеру.
3. Добавьте каналы в разделе **Источники** и нажмите **Активировать** рядом с каждым новым каналом. Проверьте ключевые слова.
4. При `COLLECTOR_ENABLED=true` API автоматически запускает сбор после входа в Telegram и при перезапуске сервера. Без Redis сбор работает в процессе API. С Redis запустите также ARQ worker. Ручная остановка в разделе **Мониторинг** сохраняется до возобновления или нового подключения Telegram.
5. При отключении удаляется локальный файл сессии в `TELEGRAM_SESSION_DIR`. Параметры приложения остаются для повторного подключения. Сервер шифрует API Hash ключом `APP_ENCRYPTION_KEY` при записи в БД.

## Ключевые слова, парсинг, дедупликация, Discovery

- **Keywords**: `/api/keyword-groups` и `/api/keywords` (CRUD, группы, приоритеты, режим `any/all`, типы `positive/synonym/negative`, регистр, целые слова). `POST /api/keywords/test` проверяет текст теми же правилами, что и пайплайн. Если у пользователя нет правил, используется набор по умолчанию.
- **Pipeline** (`MessageProcessor.process`): правила → `extract_job` → `Deduplicator.upsert`. Повторная обработка сообщения идемпотентна и не меняет счётчики и логи.
- **Dedup**: точный хэш нормализованного текста, затем similarity по заголовку (0.25), тексту (0.45), контакту (0.15) и зарплате (0.15), порог `DEDUP_SIMILARITY_THRESHOLD` (0.86). Дубликат добавляет публикацию `JobSource`, увеличивает `duplicates_count` и ставит `is_duplicate=True`; `original_url` и `original_text` берутся у самой ранней публикации.
- **Discovery**: `/api/discovery/queries` (поисковые запросы), `POST /api/discovery/search` (каталоги из `DISCOVERY_CATALOG_URLS` и веб-поиск), кандидаты с дедупликацией по username, `approve` (создаёт активный источник), `reject`, `verify`.

## API и WebSocket

- Префикс `/api`: `/auth` (register/login/refresh/me), `/jobs` (фильтры, сортировки, пагинация, favorite, bulk-delete, export CSV), `/sources` (CRUD, pause/resume/check, messages, stats), `/discovery`, `/keyword-groups`, `/keywords`, `/statistics` и `/statistics/dashboard`, `/parser` (status/start/stop/logs), `/telegram` (credentials, verify-code, password, auth/status, logout), `/settings`, `/admin/users`, `/health`.
- Аутентификация: JWT access + refresh, пароли на argon2, rate limiting на auth/API/discovery.
- WebSocket: `/api/ws?token=<access>` — события `connected`, `job.created`, `job.updated`, `collector.status`, `collector.message` и другие; `ping` → `pong`; невалидный токен закрывает соединение с кодом 4401. В production pub/sub идёт через Redis.
- Интерактивная документация: `/api/docs`.

## Аналитика и мониторинг

- **Dashboard/Analytics**: `/api/statistics?days=N` возвращает `total_jobs, new_jobs, unique_jobs_count, duplicates_count, jobs_today, publications_total, new_publications, jobs_by_day, top_professions, salary_distribution, source_activity`. `unique_jobs_count` — вакансии без объединённых дубликатов, `duplicates_count` — сумма дубликатов по вакансиям, `publications_total` — все публикации `job_sources`.
- **Monitoring**: статус Collector и backend, очередь ARQ, журнал `parser_logs` с фильтрами по уровню и компоненту, кнопки запуска и остановки. Интерфейс обновляется по WebSocket и polling.

## Резервные копии, Tailscale, перенос на VPS

- `scripts/backup.ps1` делает `pg_dump` из контейнера `postgres`, сохраняет конфиги и `manifest.json`. Флаг `-IncludeSecrets` добавляет `.env` и тома, `-Encrypt` шифрует архив (AES-256-CBC + HMAC-SHA256, PBKDF2-HMAC-SHA256, 200 000 итераций).
- `scripts/restore.ps1 -BackupPath <zip|zip.enc>` проверяет пути (Zip Slip), расшифровывает архив, восстанавливает дамп в одной транзакции и при необходимости возвращает `.env` и тома.
- **Tailscale Serve**: приложение слушает `127.0.0.1`, публикация в tailnet — `tailscale serve --bg https / http://127.0.0.1:8080`. Подробности, Funnel, перенос на VPS и systemd-юнит — в [руководстве по развёртыванию](../deploy/README.md), чек-лист — в [SECURITY.md](../deploy/SECURITY.md).
- Резервные копии с `-IncludeSecrets` содержат секреты: шифруйте их и храните вне машины.

## Desktop (Tauri 2)

Инструкции в [desktop/README.md](../desktop/README.md). Кратко: `cd desktop; pnpm install; pnpm tauri dev` (нужны Rust/MSVC и WebView2), установщики — `pnpm tauri build`. Оболочка использует общий `frontend/dist` и хранит только адрес API; Telegram-секреты остаются на backend. Установщик не подписан.

## Проверки

```powershell
# backend (из backend/)
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests alembic

# frontend (из frontend/)
pnpm test
pnpm lint                                      # tsc --noEmit
pnpm build

# desktop (из корня)
cargo test --manifest-path desktop/src-tauri/Cargo.toml --lib

# весь стек
docker compose config --quiet
docker compose ps                              # все сервисы healthy
```

Покрытие: движки (parser, keywords, dedup, salary, discovery), API (auth, jobs, sources, discovery, keywords, statistics, parser/telegram, admin), Telegram auth/collector (фейковый gateway, lock, state), интеграционный сценарий от миграций Alembic до статистики и bulk delete, идемпотентность повторной обработки, шифрование и маскировка логов. Frontend покрыт Vitest-тестами страниц и API-клиента, desktop — тестом валидации URL.

## Ограничения

- Rate limit хранится в памяти процесса API; для нескольких реплик нужен общий счётчик в Redis.
- В production используется один экземпляр Collector с эксклюзивной блокировкой сессии.
- При смене `APP_ENCRYPTION_KEY` требуется повторная авторизация в Telegram.
- Живая авторизация в Telegram, реальный сбор и внешний Discovery по публичным каталогам требуют действующих креденшелов и сетевого доступа.
- Установщик desktop не подписан, поэтому SmartScreen может показывать предупреждение.
- Временные файлы, логи и резервные копии могут содержать чувствительные данные: см. [deploy/SECURITY.md](../deploy/SECURITY.md).
