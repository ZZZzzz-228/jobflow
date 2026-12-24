# JobFlow Desktop (Tauri 2)

Нативное Windows-приложение (Windows 10/11, WebView2), использующее тот же React-интерфейс из `frontend/`.

## Что делает desktop-оболочка

- Открывает общий frontend (`frontend/dist` в релизе, `http://localhost:5173` в режиме `dev`).
- Хранит адрес backend (`api_base`) в `%APPDATA%\com.jobagg.desktop\settings.json` и валидирует его (только `http://`/`https://`, без query/fragment).
  Команды Rust: `get_api_base`, `set_api_base`, `default_api_base`.
- В интерфейсе «Настройки → Подключение к API» можно указать локальный (`http://127.0.0.1:8000`) или удалённый backend (например, Tailscale Serve адрес). В браузере эта настройка хранится в `localStorage`.
- **Telegram credentials и session-файлы во frontend/desktop не хранятся**: авторизация идёт через API, секреты шифруются на backend, session-файлы лежат в volume `telegram_sessions` / каталоге backend.
- Статус Collector, мониторинг и live-обновления работают через тот же API/WebSocket.
- Системные уведомления: в Windows 10/11 Tauri WebView2 поддерживает стандартный Web Notification API — при разрешении frontend может показать системное уведомление о новых вакансиях (если сценарий уведомлений включён и коллектор работает).

## Требования для сборки

- Windows 10/11 x64 с WebView2 Runtime (обычно уже установлен; иначе — Evergreen Bootstrapper от Microsoft).
- Rust (stable) + MSVC Build Tools (Visual Studio C++ workload).
- Node.js 20+ и pnpm.
- Для сборки установщиков — NSIS и/или WiX (Tauri CLI скачивает необходимые инструменты автоматически).

## Команды

```powershell
# из каталога desktop\
pnpm install                          # только если ещё нет node_modules (не коммитится)
pnpm tauri dev                        # откроет окно и запустит Vite на :5173
pnpm tauri build                      # собирает NSIS/MSI установщики в src-tauri\target\release\bundle
cargo test --manifest-path src-tauri/Cargo.toml   # юнит-тест валидации URL
```

Tauri CLI можно запускать и через `cargo`: `cargo install tauri-cli --version "^2" && cargo tauri dev`.

## Конфигурация

`src-tauri/tauri.conf.json`:
- `identifier`: `com.jobagg.desktop`
- `frontendDist`: `../../frontend/dist` (общая сборка React)
- `devUrl`: `http://localhost:5173`
- `beforeDevCommand`: `pnpm --dir ../frontend dev`
- `beforeBuildCommand`: `pnpm --dir ../frontend build`

CSP разрешает подключения к локальному backend (`http://127.0.0.1:8000`), dev-серверу Vite и удалённым HTTPS/WSS адресам.

## Ограничения

- Проверено: `cargo test --manifest-path src-tauri/Cargo.toml --lib` (1 тест валидации URL) и `cargo check`. Полная сборка установщиков `pnpm tauri build` (NSIS/MSI) не запускалась.
- Иконки в `src-tauri/icons/` подготовлены для тестовой сборки. Для публикации настройте подпись кода (Authenticode-сертификат) — неподписанный установщик SmartScreen будет предупреждать.
- Модуль уведомлений опирается на Web Notification API; отдельный нативный toast-плагин не подключён.
- Сборка установщика требует установленного Rust/WebView2; `pnpm tauri build` проверьте на машине разработчика.

