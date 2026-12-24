import { Brand } from '../components/layout/AppShell';
import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import { api, TOKEN_KEY, REFRESH_KEY, type RegisterResponse, type TokenResponse } from '../lib/api';
import { Button, Card, Field, Input } from '../components/ui';

export function LoginPage() {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [username, setUsername] = useState('');
  const [notice, setNotice] = useState<string | null>(null);
  const navigate = useNavigate();

  const mutation = useMutation({
    mutationFn: (): Promise<TokenResponse | RegisterResponse> =>
      mode === 'register'
        ? api.auth.register({ email: email.trim(), password, username: username.trim() || undefined })
        : api.auth.login({ email: email.trim(), password }),
    onSuccess: (data) => {
      if ('access_token' in data) {
        localStorage.setItem(TOKEN_KEY, data.access_token);
        localStorage.setItem(REFRESH_KEY, data.refresh_token);
        navigate(data.user.role === 'admin' ? '/' : '/jobs', { replace: true });
        return;
      }
      setNotice(data.detail || 'Заявка на регистрацию отправлена. Ожидайте одобрения администратора.');
      setPassword('');
      setMode('login');
    },
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (!email.trim() || !password) return;
    setNotice(null);
    mutation.mutate();
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-canvas px-4 py-10">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center">
          <Brand />
        </div>
        <Card className="p-6 sm:p-9">
          <h1 className="text-2xl font-semibold text-ink">{mode === 'login' ? 'Вход в JobFlow' : 'Регистрация'}</h1>
          <p className="mt-1 text-sm text-muted">
            {mode === 'login' ? 'Агрегатор вакансий из Telegram-каналов' : 'После регистрации доступ откроет администратор. Пароль — не менее 8 символов.'}
          </p>
          {notice && (
            <div role="status" data-testid="register-pending" className="mt-4 rounded-md border border-ok/40 bg-ok/10 px-3 py-2 text-sm text-ok">
              {notice}
            </div>
          )}
          <form className="mt-6 space-y-5" onSubmit={submit}>
            {mode === 'register' && (
              <Field label="Имя пользователя" htmlFor="login-username">
                <Input id="login-username" data-testid="register-username" value={username} onChange={(e) => setUsername(e.target.value)} placeholder="Например, Иван" autoComplete="username" />
              </Field>
            )}
            <Field label="Email" htmlFor="login-email">
              <Input id="login-email" data-testid="login-email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" autoComplete="email" />
            </Field>
            <Field label="Пароль" htmlFor="login-password">
              <Input id="login-password" data-testid="login-password" type="password" required value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} />
            </Field>
            {mutation.error && (
              <div role="alert" data-testid="login-error" className="rounded-md border border-danger/40 bg-danger/10 px-3 py-2 text-xs text-danger">
                {(mutation.error as Error).message}
              </div>
            )}
            <Button type="submit" data-testid="login-submit" className="w-full" disabled={mutation.isPending}>
              {mutation.isPending ? 'Проверка…' : mode === 'login' ? 'Войти' : 'Создать аккаунт'}
            </Button>
          </form>
          <button
            type="button"
            data-testid="login-toggle-mode"
            className="mt-4 w-full text-center text-sm text-accent underline-offset-2 hover:text-ink hover:underline"
            onClick={() => {
              setMode(mode === 'login' ? 'register' : 'login');
              setNotice(null);
              mutation.reset();
            }}
          >
            {mode === 'login' ? 'Нет аккаунта? Зарегистрироваться' : 'Уже есть аккаунт? Войти'}
          </button>
        </Card>
      </div>
    </div>
  );
}

