import { describe, expect, it } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { Route, Routes } from 'react-router-dom';
import { LoginPage } from '../pages/LoginPage';
import { installFetchMock, renderPage } from './helpers';

function renderLogin(route = '/login') {
  return renderPage(
    <Routes>
      <Route path="/login/:provider?" element={<LoginPage />} />
      <Route path="/" element={<div data-testid="home-page">Home</div>} />
      <Route path="/jobs" element={<div data-testid="jobs-page">Jobs</div>} />
    </Routes>,
    { route, token: null },
  );
}

describe('LoginPage', () => {
  it('clears and hides the password when switching modes but keeps the email', async () => {
    const user = userEvent.setup();
    installFetchMock(() => ({ body: { email: true } }));
    renderLogin();
    await user.type(screen.getByLabelText('Электронная почта'), 'test@example.local');
    await user.type(screen.getByLabelText('Пароль'), 'test-password');
    await user.click(screen.getByRole('button', { name: 'Показать пароль' }));
    expect(screen.getByTestId('login-password')).toHaveAttribute('type', 'text');
    await user.click(screen.getByTestId('login-toggle-mode'));
    expect(screen.getByLabelText('Электронная почта')).toHaveValue('test@example.local');
    expect(screen.getByLabelText('Пароль')).toHaveValue('');
    expect(screen.getByTestId('login-password')).toHaveAttribute('type', 'password');
    expect(screen.getByTestId('login-password')).toHaveAttribute('minlength', '8');
    await user.type(screen.getByLabelText('Пароль'), 'new-password');
    await user.click(screen.getByTestId('login-toggle-mode'));
    expect(screen.getByLabelText('Пароль')).toHaveValue('');
  });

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
    expect(calls.find(c => c.url.endsWith('/auth/login'))?.body).toEqual({ email: 'owner@example.local', password: 'TestPass123!' });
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

    const { client } = renderLogin();
    // Keep inactive data between logout and login as in the browser.
    client.setQueryDefaults(['auth'], { gcTime: Infinity });
    client.setQueryDefaults(['jobs'], { gcTime: Infinity });
    client.setQueryData(['auth', 'me'], { role: 'admin' });
    client.setQueryData(['jobs'], { items: ['old'] });
    await user.type(screen.getByTestId('login-email'), 'user@example.local');
    await user.type(screen.getByTestId('login-password'), 'TestPass123!');
    await user.click(screen.getByTestId('login-submit'));

    expect(await screen.findByTestId('jobs-page')).toBeInTheDocument();
    expect(localStorage.getItem('access_token')).toBe('user-access');
    expect(client.getQueryData(['auth', 'me'])).toMatchObject({ role: 'user' });
    expect(client.getQueryData(['jobs'])).toBeUndefined();
  });

  it('only offers configured providers and keeps password login available', async () => {
    installFetchMock(() => ({ body: { email: false, google: false, telegram: true } }));
    renderLogin();
    expect(await screen.findByRole('button', { name: 'Продолжить через Telegram' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'Продолжить через Google' })).toBeNull();
    expect(screen.queryByTestId('login-toggle-mode')).toBeNull();
    expect(screen.getByRole('button', { name: 'Войти' })).toBeEnabled();
  });

  it('lets the user start again if the code expired before resend', async () => {
    const user = userEvent.setup();
    installFetchMock(url => {
      if (url.endsWith('/register')) return { status: 202, body: { challenge_id: 'first', expires_in: 600, resend_after: 0 } };
      if (url.endsWith('/resend')) return { status: 410, body: { detail: 'Начните регистрацию заново.' } };
      return { body: { email: true } };
    });
    renderLogin();
    await user.click(await screen.findByTestId('login-toggle-mode'));
    await user.type(screen.getByTestId('login-email'), 'new@example.com');
    await user.type(screen.getByTestId('login-password'), 'StrongPass1');
    await user.click(screen.getByTestId('login-submit'));
    await user.click(await screen.findByText('Отправить код ещё раз'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Начните регистрацию заново.');
    expect(screen.getByTestId('login-email')).toHaveValue('new@example.com');
    expect(screen.getByTestId('login-password')).toHaveValue('');
    expect(screen.getByTestId('login-submit')).toHaveTextContent('Получить код');
  });

  it('only signs up after a correct email code and can resend', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock(url => {
      if (url.endsWith('/register')) return { status: 202, body: { challenge_id: 'first', expires_in: 600, resend_after: 0 } };
      if (url.endsWith('/register/resend')) return { status: 202, body: { challenge_id: 'second', expires_in: 600, resend_after: 60 } };
      if (url.endsWith('/register/verify')) return { body: { access_token: 'verified', refresh_token: 'fresh', user: { role: 'user' } } };
      return { body: { email: true, google: true, telegram: true } };
    });
    renderLogin();
    await user.click(await screen.findByTestId('login-toggle-mode'));
    expect(await screen.findByRole('button', {name:'Продолжить через Google'})).toBeInTheDocument();
    expect(screen.getByRole('button', {name:'Продолжить через Telegram'})).toBeInTheDocument();
    await user.type(screen.getByTestId('register-username'), 'Новый');
    await user.type(screen.getByTestId('login-email'), 'new@example.com');
    await user.type(screen.getByTestId('login-password'), 'StrongPass1');
    await user.click(screen.getByTestId('login-submit'));
    expect(await screen.findByText('Проверьте почту')).toBeInTheDocument();
    expect(calls.find(c => c.url.endsWith('/register'))?.body).toEqual({ email: 'new@example.com', password: 'StrongPass1', username: 'Новый' });
    expect(localStorage.getItem('access_token')).toBeNull();
    expect(screen.getByTestId('login-submit')).toBeDisabled();
    await user.click(screen.getByText('Отправить код ещё раз'));
    expect(await screen.findByText(/через 60 с/)).toBeDisabled();
    await user.type(screen.getByLabelText('Код из письма'), '013456');
    await user.click(screen.getByTestId('login-submit'));
    expect(await screen.findByTestId('jobs-page')).toBeInTheDocument();
    expect(calls.find(c => c.url.endsWith('/verify'))?.body).toEqual({challenge_id:'second',code:'013456'});
    expect(localStorage.getItem('access_token')).toBe('verified');
  });

  it.each(['telegram','google'])('exchanges the %s callback code once', async provider => {
    const {calls} = installFetchMock(url => url.endsWith('/finish')
      ? { body: { access_token:'verified', refresh_token:'fresh', user:{role:'user'} } }
      : { body: {} });
    renderLogin('/login/' + provider + '?code=sample&state=state');
    await waitFor(() => expect(screen.getByTestId('jobs-page')).toBeInTheDocument());
    const exchanges = calls.filter(c => c.url.endsWith('/oidc/' + provider + '/finish'));
    expect(exchanges).toHaveLength(1);
    expect(exchanges[0].body).toEqual({code:'sample',state:'state'});
    expect(localStorage.getItem('access_token')).toBe('verified');
  });

  it('handles cancellation without requesting tokens', async () => {
    const {calls} = installFetchMock(() => ({body:{email:true}}));
    renderLogin('/login/telegram?error=access_denied');
    expect(await screen.findByRole('alert')).toHaveTextContent('Вход отменён');
    expect(calls.some(c => c.url.endsWith('/finish'))).toBe(false);
  });
});
