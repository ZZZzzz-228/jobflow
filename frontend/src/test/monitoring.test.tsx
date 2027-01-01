import { describe, expect, it, vi } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MonitoringPage } from '../pages/MonitoringPage';
import { installFetchMock, renderPage } from './helpers';

const collector = {
  status: 'stopped', instance_id: 'inst-abc-123', worker_mode: 'docker', telegram_username: 'jobagg_acc', telegram_phone_masked: '+7***00',
  started_at: null, last_heartbeat_at: null, last_message_at: '2026-12-22T10:00:00Z', last_import_at: '2026-12-22T09:00:00Z', last_error_at: null, last_error: null,
  messages_processed: 120, jobs_found: 15, messages_today: 4, active_sources: 2, queue_size: 0, stop_requested_at: null, flood_wait_until: null,
  auth_state: 'authorized', last_reconnect_at: null, is_stale: false,
};

const parserPayload = (overrides: Record<string, unknown> = {}) => ({
  collector, queue: { enabled: false, size: null }, backend: { status: 'ok', version: '0.1.0', database: 'sqlite', redis: 'disabled' },
  last_import_at: '2026-12-22T09:00:00Z',
  errors_recent: [{ id: 9, component: 'parser', level: 'error', event: 'message_error', message_id: 3, job_id: null, source_id: 1, message: 'Telegram недоступен', details: null, duration_ms: null, created_at: '2026-12-22T10:05:00Z' }],
  hints: ['Запустите Collector локально: python -m app.worker.local_collector'],
  ...overrides,
});

describe('MonitoringPage', () => {
  it('shows the measured backlog and requeues failed messages', async () => {
    const user = userEvent.setup();
    let failed = 2;
    installFetchMock((url, init) => {
      if (url.endsWith('/api/parser/retry') && init.method === 'POST') {
        failed = 0;
        return { body: { retried: 2 } };
      }
      if (url.endsWith('/api/parser/status')) return { body: parserPayload({
        queue: { enabled: false, size: null, pending: 15 - failed, failed, lag_seconds: 68 },
      }) };
      return { body: [] };
    });
    renderPage(<MonitoringPage />);
    expect(await screen.findByText('68 с')).toBeInTheDocument();
    expect(screen.getByText('13')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Повторить обработку' }));
    expect(await screen.findByTestId('parser-notice')).toHaveTextContent('Возвращено в очередь 2');
    await waitFor(() => expect(screen.queryByText('Повторить обработку')).toBeNull());
  });

  it('renders collector state, logs and start command hint', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.endsWith('/api/parser/status')) return { body: parserPayload() };
      if (url.endsWith('/api/parser/start') && init.method === 'POST') {
        return { body: { status: 'starting', message: 'Collector ожидает запуска', enqueued: false, command: 'python -m app.worker.local_collector' } };
      }
      if (url.endsWith('/api/parser/stop') && init.method === 'POST') return { body: { status: 'stopping', message: 'Запрошена корректная остановка Collector' } };
      if (url.includes('/api/parser/logs')) {
        return { body: [{ id: 1, component: 'parser', level: 'info', event: 'job_created', message_id: 7, job_id: 42, source_id: 1, message: 'Вакансия создана', details: null, duration_ms: 12.5, created_at: '2026-12-22T10:00:00Z' }] };
      }
      return { body: {} };
    });

    renderPage(<MonitoringPage />);
    expect(await screen.findByTestId('collector-status-card')).toHaveTextContent('Остановлен');
    expect(screen.getByText(/Обработано сообщений/)).toBeInTheDocument();
    expect(screen.getByText(/python -m app.worker.local_collector/)).toBeInTheDocument();
    expect(await screen.findByTestId('parser-log-row')).toHaveTextContent('job_created');

    await user.click(screen.getByTestId('parser-start'));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/parser/start'))).toBe(true));
    expect(await screen.findByTestId('parser-notice')).toHaveTextContent('python -m app.worker.local_collector');

    expect(screen.getByTestId('parser-stop')).toBeDisabled();

    await user.type(screen.getByTestId('logs-component'), 'discovery');
    await waitFor(() => expect(calls.some((c) => c.url.includes('/api/parser/logs') && c.url.includes('component=discovery'))).toBe(true));
  });

  it('shows unauthorized hint when start is rejected with 409', async () => {
    const user = userEvent.setup();
    installFetchMock((url, init) => {
      if (url.endsWith('/api/parser/start') && init.method === 'POST') {
        return { status: 409, body: { detail: 'Telegram-аккаунт не авторизован. Подключите его в разделе «Настройки».' } };
      }
      if (url.endsWith('/api/parser/status')) return { body: parserPayload({ hints: ['Подключите Telegram-аккаунт в разделе «Настройки».'], errors_recent: [] }) };
      if (url.includes('/api/parser/logs')) return { body: [] };
      return { body: {} };
    });
    renderPage(<MonitoringPage />);
    await user.click(await screen.findByTestId('parser-start'));
    expect(await screen.findByTestId('parser-notice')).toHaveTextContent('не авторизован');
    expect(await screen.findByTestId('logs-empty')).toBeInTheDocument();
    expect(within(await screen.findByTestId('parser-logs-table')).queryByTestId('parser-log-row')).toBeNull();
  });

  it('handles missing WebSocket implementation gracefully', () => {
    const original = globalThis.WebSocket;
    vi.stubGlobal('WebSocket', undefined);
    try {
      installFetchMock((url) => (url.endsWith('/api/parser/status') ? { body: parserPayload({ errors_recent: [] }) } : { body: [] }));
      renderPage(<MonitoringPage />);
      expect(screen.getByTestId('ws-status')).toHaveTextContent('offline');
    } finally {
      vi.stubGlobal('WebSocket', original);
    }
  });
});

