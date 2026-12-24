import { describe, expect, it } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { LoginPage } from '../pages/LoginPage';
import { installFetchMock, renderPage } from './helpers';

function renderLogin() {
  return renderPage(
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<div data-testid="home-page">Home</div>} />
      <Route path="/jobs" element={<div data-testid="jobs-page">Jobs</div>} />
    </Routes>,
    { route: '/login', token: null },
  );
}

describe('LoginPage', () => {
  it('logs in, stores tokens and navigates to dashboard', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url) => {
      if (url.endsWith('/api/auth/login')) {
        return { body: { access_token: 'access-123', refresh_token: 'refresh-456', token_type: 'bearer', expires_in: 3600, user: { id: 1, email: 'owner@example.local', username: 'owner', role: 'admin', is_active: true, created_at: '2026-12-20T00:00:00Z' } } };
      }
      return { body: {} };
    });

    renderLogin();
    await user.type(screen.getByTestId('login-email'), 'owner@example.local');
    await user.type(screen.getByTestId('login-password'), 'TestPass123!');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('home-page')).toBeInTheDocument();
    expect(localStorage.getItem('access_token')).toBe('access-123');
    expect(localStorage.getItem('refresh_token')).toBe('refresh-456');
    expect(calls[0].body).toEqual({ email: 'owner@example.local', password: 'TestPass123!' });
  });

  it('shows API error detail and does not store tokens', async () => {
    const user = userEvent.setup();
    installFetchMock(() => ({ status: 401, body: { detail: 'Неверный email или пароль' } }));

    renderLogin();
    await user.type(screen.getByTestId('login-email'), 'owner@example.local');
    await user.type(screen.getByTestId('login-password'), 'wrong');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('login-error')).toHaveTextContent('Неверный email или пароль');
    expect(localStorage.getItem('access_token')).toBeNull();
  });

  it('logs in a regular user and opens the jobs page', async () => {
    const user = userEvent.setup();
    installFetchMock((url) => {
      if (url.endsWith('/api/auth/login')) {
        return { body: { access_token: 'user-access', refresh_token: 'user-refresh', token_type: 'bearer', expires_in: 3600, user: { id: 2, email: 'user@example.local', username: 'Иван', role: 'user', approval_status: 'approved', is_active: true, created_at: '2026-12-20T00:00:00Z' } } };
      }
      return { body: {} };
    });

    renderLogin();
    await user.type(screen.getByTestId('login-email'), 'user@example.local');
    await user.type(screen.getByTestId('login-password'), 'TestPass123!');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('jobs-page')).toBeInTheDocument();
    expect(localStorage.getItem('access_token')).toBe('user-access');
  });

  it('submits registration, shows the pending approval notice and stores no tokens', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url) => {
      if (url.endsWith('/api/auth/register')) {
        return { status: 201, body: { detail: 'Заявка на регистрацию отправлена. Доступ откроется после одобрения администратором.', approval_status: 'pending', user: { id: 2, email: 'new@example.local', username: 'Новый', role: 'user', approval_status: 'pending', is_active: true, created_at: '2026-12-20T00:00:00Z' } } };
      }
      return { body: {} };
    });
    renderLogin();
    await user.click(screen.getByTestId('login-toggle-mode'));
    await user.type(screen.getByTestId('register-username'), 'Новый');
    await user.type(screen.getByTestId('login-email'), 'new@example.local');
    await user.type(screen.getByTestId('login-password'), 'StrongPass1');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('register-pending')).toHaveTextContent('после одобрения администратором');
    expect(calls.find((c) => c.url.endsWith('/api/auth/register'))?.body).toEqual({ email: 'new@example.local', password: 'StrongPass1', username: 'Новый' });
    expect(localStorage.getItem('access_token')).toBeNull();
    expect(screen.queryByTestId('home-page')).toBeNull();
    await waitFor(() => expect(screen.getByTestId('login-submit')).toHaveTextContent('Войти'));
  });

  it('explains that a pending account cannot log in yet', async () => {
    const user = userEvent.setup();
    installFetchMock(() => ({ status: 403, body: { detail: 'Учётная запись ожидает одобрения администратора' } }));

    renderLogin();
    await user.type(screen.getByTestId('login-email'), 'pending@example.local');
    await user.type(screen.getByTestId('login-password'), 'TestPass123!');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('login-error')).toHaveTextContent('ожидает одобрения администратора');
    expect(localStorage.getItem('access_token')).toBeNull();
  });
});

