import { describe, expect, it } from 'vitest';
import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { SettingsPage } from '../pages/SettingsPage';
import { AuthProvider, clearSession } from '../hooks/useAuth';
import { installFetchMock, renderPage } from './helpers';

const settings = { timezone: 'UTC', locale: 'ru', theme: 'dark', default_currency: 'RUB', notifications_enabled: true, min_relevance_score: 0, jobs_page_size: 50 };

function telegramStatus(overrides: Record<string, unknown> = {}) {
  return {
    is_authorized: false, auth_state: 'unauthorized', phone_masked: null, telegram_username: null, telegram_user_id: null,
    authorized_at: null, collector_status: 'stopped', active_sources: 0, pending_flow_id: null, pending_stage: null, ...overrides,
  };
}

type ExtraHandler = (url: string, init: RequestInit) => { status?: number; body: unknown } | undefined;

function baseHandler(extra: ExtraHandler, telegramOverride?: () => Record<string, unknown>) {
  return (url: string, init: RequestInit) => {
    const method = (init.method || 'GET').toUpperCase();
    const handled = extra(url, init);
    if (handled) return handled;
    if (url.endsWith('/api/settings') && method === 'PATCH') {
      return { body: { ...settings, ...(init.body ? JSON.parse(String(init.body)) : {}) } };
    }
    if (url.endsWith('/api/settings')) return { body: settings };
    if (url.endsWith('/api/auth/me') && method === 'PATCH') return { body: { id: 1, email: 'owner@example.local', username: 'admin', role: 'admin', is_active: true, created_at: '2026-12-20T00:00:00Z' } };
    if (url.endsWith('/api/auth/me')) return { body: { id: 1, email: 'owner@example.local', username: 'owner', role: 'admin', is_active: true, created_at: '2026-12-20T00:00:00Z' } };
    if (url.endsWith('/api/telegram/auth/status')) return { body: telegramOverride ? telegramOverride() : telegramStatus() };
    if (url.endsWith('/api/telegram/logout') && method === 'POST') return { body: { detail: 'Telegram-аккаунт отключён, session-файл удалён' } };
    return { body: {} };
  };
}

function renderSettings() {
  return renderPage(<AuthProvider enabled logout={clearSession}><SettingsPage /></AuthProvider>);
}

describe('SettingsPage', () => {
  it('uses server keys for QR login and shows the two-factor step', async () => {
    const user = userEvent.setup();
    installFetchMock(baseHandler((url) => {
      if (url.endsWith('/telegram/qr')) return { body: { flow_id: 'qr1', image: 'data:image/svg+xml;base64,PHN2Zy8+' } };
      if (url.endsWith('/telegram/qr/status')) return { body: { flow_id: 'qr1', stage: 'password_requested' } };
    }, () => telegramStatus({ app_configured: true, auto_collect: true })));
    renderSettings();
    await user.click(await screen.findByText('Подключить по QR-коду'));
    expect(await screen.findByTestId('telegram-password-input')).toBeInTheDocument();
    expect(screen.queryByTestId('telegram-api-hash')).toBeNull();
  });

  it('sends just the phone when the app is configured', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock(baseHandler((url) => {
      if (url.endsWith('/telegram/credentials')) return { body: { flow_id: 'p1', stage: 'code_requested' } };
    }, () => telegramStatus({ app_configured: true })));
    renderSettings();
    await user.click(await screen.findByText('По номеру телефона'));
    await user.type(screen.getByTestId('telegram-phone'), '+79000000000');
    await user.click(screen.getByTestId('telegram-send-code'));
    expect(await screen.findByTestId('telegram-code-input')).toBeInTheDocument();
    expect(calls.find(c => c.url.endsWith('/telegram/credentials'))?.body).toEqual({ phone: '+79000000000' });
  });

  it('saves profile and preferences', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock(baseHandler(() => undefined));
    renderSettings();

    const usernameInput = await screen.findByTestId('profile-username');
    await waitFor(() => expect((usernameInput as HTMLInputElement).value).toBe('owner'));
    await user.clear(usernameInput);
    await user.type(usernameInput, 'admin');
    await user.click(screen.getByTestId('profile-save'));
    await waitFor(() => expect(calls.some((c) => c.method === 'PATCH' && c.url.endsWith('/api/auth/me') && (c.body as { username: string }).username === 'admin')).toBe(true));

    await user.selectOptions(await screen.findByTestId('settings-theme'), 'light');
    await waitFor(() => expect(document.documentElement.classList.contains('dark')).toBe(false));
    await user.click(screen.getByTestId('settings-save'));
    await waitFor(() => {
      const patch = calls.find((c) => c.method === 'PATCH' && c.url.endsWith('/api/settings'));
      expect(patch?.body).toMatchObject({ theme: 'light', timezone: 'UTC', default_currency: 'RUB' });
    });
    expect(await screen.findByText('Настройки сохранены')).toBeInTheDocument();
  });

  it('walks through Telegram code and 2FA password flow', async () => {
    const user = userEvent.setup();
    let authorized = false;
    let statusCalls = 0;
    const { calls } = installFetchMock(baseHandler((url, init) => {
      const method = (init.method || 'GET').toUpperCase();
      if (url.endsWith('/api/telegram/credentials') && method === 'POST') {
        return { body: { flow_id: 'flow-1', stage: 'code_requested', phone_masked: '+7***00', message: 'Код отправлен' } };
      }
      if (url.endsWith('/api/telegram/credentials/verify-code') && method === 'POST') {
        return { body: { flow_id: 'flow-1', stage: 'password_requested', message: 'Введите пароль 2FA' } };
      }
      if (url.endsWith('/api/telegram/credentials/password') && method === 'POST') {
        authorized = true;
        return { body: { flow_id: null, stage: 'completed', message: 'Telegram подключён' } };
      }
      return undefined;
    }, () => {
      statusCalls += 1;
      void statusCalls;
      return authorized
        ? telegramStatus({ is_authorized: true, auth_state: 'authorized', telegram_username: 'jobagg_acc', phone_masked: '+7***00', pending_flow_id: null, pending_stage: null })
        : telegramStatus();
    }));

    renderSettings();
    await user.type(await screen.findByTestId('telegram-api-id'), '123456');
    await user.type(screen.getByTestId('telegram-api-hash'), '0123456789abcdef0123456789abcdef');
    await user.type(screen.getByTestId('telegram-phone'), '+79000000000');
    await user.click(screen.getByTestId('telegram-send-code'));

    const codeInput = await screen.findByTestId('telegram-code-input');
    expect(calls.find((c) => c.url.endsWith('/api/telegram/credentials'))?.body).toEqual({ api_id: 123456, api_hash: '0123456789abcdef0123456789abcdef', phone: '+79000000000' });
    await user.type(codeInput, '12345');
    await user.click(screen.getByTestId('telegram-code-submit'));

    const passwordInput = await screen.findByTestId('telegram-password-input');
    expect(calls.find((c) => c.url.endsWith('/api/telegram/credentials/verify-code'))?.body).toEqual({ flow_id: 'flow-1', code: '12345' });
    await user.type(passwordInput, 'my-2fa-password');
    await user.click(screen.getByTestId('telegram-password-submit'));

    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/telegram/credentials/password'))).toBe(true));
    expect(calls.find((c) => c.url.endsWith('/api/telegram/credentials/password'))?.body).toEqual({ flow_id: 'flow-1', password: 'my-2fa-password' });
    expect(await screen.findByTestId('telegram-logout')).toBeInTheDocument();
    await waitFor(() => expect(screen.getByTestId('telegram-status-badge')).toHaveTextContent('Подключён'));
  });

  it('shows API error for invalid credentials and confirms logout', async () => {
    const user = userEvent.setup();
    let authorized = true;
    const { calls } = installFetchMock(baseHandler((url, init) => {
      const method = (init.method || 'GET').toUpperCase();
      if (url.endsWith('/api/telegram/credentials') && method === 'POST') return { status: 400, body: { detail: 'Неверный api_id или api_hash' } };
      if (url.endsWith('/api/telegram/logout') && method === 'POST') {
        authorized = false;
        return { body: { detail: 'Telegram-аккаунт отключён, session-файл удалён' } };
      }
      return undefined;
    }, () => (authorized
      ? telegramStatus({ is_authorized: true, auth_state: 'authorized', telegram_username: 'jobagg_acc' })
      : telegramStatus())));

    renderSettings();
    await user.click(await screen.findByTestId('telegram-logout'));
    const dialog = await screen.findByRole('dialog');
    await user.click(within(dialog).getByRole('button', { name: 'Отключить' }));
    await waitFor(() => expect(calls.some((c) => c.url.endsWith('/api/telegram/logout') && c.method === 'POST')).toBe(true));
    expect(await screen.findByTestId('telegram-message')).toHaveTextContent('session-файл удалён');

    await user.type(await screen.findByTestId('telegram-api-id'), '1');
    await user.type(screen.getByTestId('telegram-api-hash'), 'bad-hash');
    await user.type(screen.getByTestId('telegram-phone'), '+79000000000');
    await user.click(screen.getByTestId('telegram-send-code'));
    expect(await screen.findByText('Неверный api_id или api_hash')).toBeInTheDocument();
  });
});

