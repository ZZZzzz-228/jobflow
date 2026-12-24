# Развёртывание, Tailscale и перенос на VPS

Документ описывает production-режим через Docker Compose, безопасный удалённый доступ через Tailscale Serve, перенос данных с Windows на VPS, резервное копирование/восстановление и ограничения безопасности.

## 1. Состав production-стека (`docker-compose.yml`)

| Сервис | Образ / сборка | Назначение | Порты |
|---|---|---|---|
| `postgres` | `postgres:16-alpine` | Основная БД, volume `postgres_data` | только внутри `backend_net` |
| `redis` | `redis:7-alpine` | ARQ-очередь и pub/sub для WebSocket, volume `redis_data` | только внутри `backend_net` |
| `backend` | `docker/backend.Dockerfile` | FastAPI API (uvicorn), миграции при старте | только внутри сети |
| `worker` | `docker/worker.Dockerfile` | ARQ worker + Telegram Collector (Telethon) | нет входящих портов |
| `frontend` | `docker/frontend.Dockerfile` | nginx: статика React + прокси `/api` и `/api/ws` | `127.0.0.1:8080` (меняется `FRONTEND_PORT`) |

Сети:
- `backend_net` (`internal: true`) — связь между сервисами; из интернета недоступна, наружу ничего не публикуется.
- `egress_net` — только у `backend` и `worker`, чтобы Telethon и Discovery Engine могли ходить в Telegram и публичные каталоги.
- `frontend_net` — только у `frontend`, чтобы Docker мог опубликовать порт `127.0.0.1:8080` (Docker Desktop не публикует порты контейнеров, подключённых лишь к internal-сети). Проксирование `/api` и `/api/ws` идёт по `backend_net`.

Тома: `postgres_data`, `redis_data`, `telegram_sessions`, `application_data`. Все сервисы имеют healthcheck и `restart: unless-stopped`.

## 2. Первичная настройка на Windows или VPS

Требования: Docker Engine/Desktop с Compose v2, PowerShell 5.1+.

```powershell
# из корня репозитория
.\scripts\bootstrap.ps1
```

Если порт `8080` на машине занят (например, локальным Apache/nginx), укажите другой:

```powershell
.\scripts\bootstrap.ps1 -FrontendPort 8088
```

Другие флаги: `-AdminEmail you@example.com` (переопределить e-mail администратора), `-NoBuild` (не пересобирать образы), `-ShowAdminPassword` (показать пароль администратора из `.env`), `-WaitSeconds 300` (ожидание `/api/health`).

Скрипт:
1. копирует `.env.production.example` → `.env` (если файла нет);
2. генерирует `JWT_SECRET`, `APP_ENCRYPTION_KEY` (Fernet), `ADMIN_PASSWORD`, `POSTGRES_PASSWORD`, если они пусты;
3. заменяет зарезервированный домен `.local` в `ADMIN_EMAIL` на `admin@example.com` (валидатор e-mail в API отклоняет `.local`);
4. запускает `docker compose up -d --build` и ждёт `/api/health`;
5. создаёт администратора из `.env` (`docker compose exec backend python /app/scripts/init_admin.py`).

Пароль администратора хранится только в `.env` (файл в `.gitignore`). Показать его в консоли можно флагом `-ShowAdminPassword` — не делайте этого на общем экране.

Полезные команды:

```powershell
docker compose ps
docker compose logs -f backend worker
docker compose restart backend worker
docker compose down                 # остановить, данные в volumes сохраняются
docker compose down -v              # ОПАСНО: удаляет volumes (БД, сессии, ключи)
```

## 3. Docker secrets и переменные окружения

- Секреты не попадают в образы: Dockerfile не копирует `.env`, в `.dockerignore` исключены `.env`, `secrets/`, `data/`, `*.session`.
- В production передавайте секреты через `.env` с ограниченными правами (или Docker secrets / секреты CI, смонтированные как файлы и переданные переменными окружения).
- Обязательные ключи: `POSTGRES_PASSWORD`, `JWT_SECRET` (≥32 случайных байт), `APP_ENCRYPTION_KEY` (Fernet), `ADMIN_PASSWORD`. Приложение отказывается стартовать в production без `DATABASE_URL`.
- `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, `TELEGRAM_PHONE` в `.env` не обязательны: их вводят в интерфейсе «Настройки → Telegram-аккаунт». `api_hash` шифруется `APP_ENCRYPTION_KEY` и хранится в БД (таблица `telegram_credentials`), session-файлы Telethon — в volume `telegram_sessions`; бинарный ключ шифрования — в `application_data`.
- Логи не содержат секретов: `app.core.logging.redact_secrets` маскирует токены/ключи, пароли и коды не логируются.

## 4. Доступ с другого устройства через Tailscale Serve

Основной сценарий: приложение слушает только `127.0.0.1:8080`; Tailscale Serve публикует его внутри вашего tailnet по HTTPS с автоматическим сертификатом.

```powershell
# Windows-хост или VPS с установленным Tailscale и включённым MagicDNS/HTTPS
tailscale serve --bg https / http://127.0.0.1:8080
tailscale serve status
```

После этого приложение доступно по `https://<имя-машины>.<tailnet>.ts.net/` только для устройств вашего tailnet. Убедитесь, что `FRONTEND_ORIGINS` в `.env` содержит этот HTTPS-адрес (или оставьте CORS для same-origin — запросы идут через тот же домен nginx).

**Funnel по умолчанию не включайте.** `tailscale funnel` открывает сервис в публичный интернет — это допустимо только при осознанном решении и дополнительной защите: сильный `JWT_SECRET`, уникальный `APP_ENCRYPTION_KEY`, обязательная авторизация, ограничение `RATE_LIMIT_*`, HTTPS, мониторинг логов. Tailscale не заменяет аутентификацию: API защищён JWT, у auth- и Telegram-эндпоинтов свой rate limit, а регистрация создаёт заявку, которая не получает доступ к данным без одобрения администратора.

**Не публикуйте PostgreSQL и Redis:**
- в `docker-compose.yml` у них нет `ports` (только `backend_net`);
- не пробрасывайте `5432`/`6379` на `0.0.0.0` вручную;
- в `docker-compose.dev.yml` порты слушают только `127.0.0.1`.

### 4.1. Публичный HTTPS через Tailscale Funnel (JobFlow на отдельном порту 8443)

Если на узле Funnel уже занят портом 443 другими сервисами, JobFlow публикуется на порту 8443 — Tailscale выпускает для него отдельный сертификат и открывает порт в интернет. На хосте должен быть свободен локальный TCP-порт 8443.

```powershell
# Фронтенд JobFlow слушает 127.0.0.1:8088 (FRONTEND_PORT в .env)
tailscale funnel --bg --yes --https=8443 http://127.0.0.1:8088
tailscale funnel status
```

Сайт будет доступен по `https://<имя-машины>.<tailnet>.ts.net:8443/`. Остановить публикацию: `tailscale funnel --https=8443 off`. Маршруты на порту 443 при этом не меняются.

Перед открытием в интернет: в `.env` должны быть сильные `JWT_SECRET`, `APP_ENCRYPTION_KEY`, `ADMIN_PASSWORD`; после правки `.env` перезапустите `backend` и `worker` (`docker compose up -d backend worker`), иначе контейнеры останутся со старыми значениями. Регистрация через `/api/auth/register` создаёт заявку со статусом `pending`: пользователь не получает токены и не может войти, пока администратор не одобрит его в разделе «Пользователи» (`/admin`). Одобренный пользователь видит только вкладку «Вакансии» и общие данные администратора; добавлять источники, менять вакансии и настройки он не может. Следите за `RATE_LIMIT_*` и списком одобренных пользователей.

## 5. Перенос проекта с Windows на VPS

1. **Резервная копия** на Windows (стек может быть остановлен для консистентности БД):
   ```powershell
   .\scripts\backup.ps1 -IncludeSecrets -RestrictPermissions
   .\scripts\backup.ps1 -IncludeSecrets -Encrypt          # .zip.enc, пароль в BACKUP_PASSWORD или запрос
   ```
   Архив содержит дамп PostgreSQL (`database.sql`), compose-файлы, `manifest.json`; с `-IncludeSecrets` — `.env` (`env.secret`), Telegram-сессии и application data. **Считайте архив секретом.**
2. **Перенос** архива на VPS безопасным каналом (SCP по SSH, Tailscale, менеджер секретов). Не через публичные файлообменники.
3. **Установка на VPS** (Ubuntu/Debian с Docker):
   ```bash
   git clone <ваш-репозиторий> /opt/jobagg && cd /opt/jobagg
   # либо скопируйте каталог без .venv, node_modules, data
   docker compose up -d postgres redis
   ```
4. **Восстановление** (PowerShell на Windows или `pwsh` на VPS):
   ```powershell
   .\scripts\restore.ps1 -BackupPath .\backups\jobagg-backup-YYYYMMDD-HHMMSS.zip -RestoreEnv -RestoreVolumes
   docker compose up -d --build
   ```
   Скрипт проверяет пути в zip, подтверждает действие (`YES` или `-Force`), подставляет пароль из `BACKUP_PASSWORD`/запроса, применяет дамп в одной транзакции и перезапускает backend/worker.
5. **Проверка:** `docker compose ps` (healthy), `curl https://<tailnet-host>/api/health`, вход в интерфейс под администратором, наличие источников/ключевых слов. При необходимости заново авторизуйте Telegram в «Настройках» (сессия могла привязаться к окружению).
6. **Tailscale Serve** на VPS: команда из раздела 4.

systemd-юнит для автозапуска compose см. `deploy/jobagg.service`. Docker Desktop на Windows также имеет опцию запуска при входе в систему; для локального `run-local.ps1` автозапуск не настраивается.

## 6. Резервное копирование и восстановление

| Что | Скрипт/команда | Замечания |
|---|---|---|
| БД | `scripts/backup.ps1` (`pg_dump --clean --if-exists`) | дамп в `backups/jobagg-backup-<timestamp>.zip` |
| Конфигурация | туда же | compose-файлы, примеры env, `manifest.json` |
| Секреты | `-IncludeSecrets` | `.env` → `env.secret`, архив шифруйте `-Encrypt` или храните на шифрованном диске |
| Telegram sessions | `-IncludeSecrets` | распакованные сессии + `RESTORE_VOLUME.json` с командой возврата в volume |
| Шифрование | `-Encrypt` | AES-256-CBC + HMAC-SHA256, ключ из пароля через PBKDF2-HMAC-SHA256 (200 000 итераций) |
| Восстановление | `scripts/restore.ps1 -BackupPath <...> [-RestoreEnv] [-RestoreVolumes] [-Force]` | без `-Force` требует ввод `YES`; проверяет пути в архиве (Zip Slip) |

Восстановление после сбоев:
- **Перезапуск Windows/Docker/сервера:** `restart: unless-stopped` поднимает сервисы; состояние в volumes, Collector продолжает с `last_message_id` и `min_id` после переподключения.
- **Отключение интернета/временная недоступность Telegram:** Collector уходит в reconnect/FloodWait, статус виден в «Мониторинге»; после восстановления связи догоняет пропущенные сообщения.
- **Повреждение данных:** восстановите БД и volumes из свежего архива; проверьте `docker compose ps`.

Автоматическое расписание: создайте задачу Планировщика Windows на `powershell -File scripts\backup.ps1 -IncludeSecrets -Encrypt -KeepLast 14` или cron/systemd timer на VPS. Храните копии вне того же диска (3-2-1).

## 7. Локальный режим разработки

```powershell
.\scripts\run-local.ps1                       # SQLite + uvicorn + локальный Collector + Vite
.\scripts\run-local.ps1 -Database postgres -DevInfra   # PostgreSQL/Redis из docker-compose.dev.yml
```

Перед первым запуском:
```powershell
cd backend; python -m venv .venv; .\.venv\Scripts\pip install -e .; cd ..
cd frontend; pnpm install; cd ..
```

Переменные для локального запуска — `.env.development.example` → `backend/.env` (или корневой `.env`). В dev по умолчанию SQLite (`backend/data/jobagg.local.db`) и пустой `REDIS_URL` (без ARQ-очереди — Collector запускается вручную/локальным процессом).

## 8. Проверка состояния

- `GET /api/health` — БД и Redis.
- «Мониторинг» в UI: Collector, heartbeat, очередь, логи, ошибки.
- `docker compose ps` — все сервисы `healthy`.
- `docker volume ls | findstr jobagg` — volumes на месте.

