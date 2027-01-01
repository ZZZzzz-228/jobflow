import { Eye, EyeOff } from 'lucide-react';
import React, { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { api, ApiError, TOKEN_KEY, REFRESH_KEY, type LoginProvider, type RegisterResponse, type TokenResponse } from '../lib/api';
import { Button, Input } from '../components/ui';
import { LoginArt } from './LoginArt';
import './LoginPage.css';

export function LoginPage() {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [visible, setVisible] = useState(false);
  const [username, setUsername] = useState('');
  const [challenge, setChallenge] = useState<RegisterResponse | null>(null);
  const [code, setCode] = useState('');
  const [remaining, setRemaining] = useState(0);
  const [socialError, setSocialError] = useState('');
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { provider } = useParams();
  const location = useLocation();
  const handled = useRef(false);
  const { data: methods } = useQuery({ queryKey: ['login-providers'], queryFn: api.auth.providers, retry: false });
  const available = (['google', 'telegram'] as const).filter(name => methods?.[name]);

  const enter = (data: TokenResponse) => {
    localStorage.setItem(TOKEN_KEY, data.access_token);
    localStorage.setItem(REFRESH_KEY, data.refresh_token);
    // Do not reuse a previous account's profile, job list or favorites after switching users.
    queryClient.removeQueries({ type: 'inactive' });
    queryClient.setQueryData(['auth', 'me'], data.user);
    navigate(data.user.role === 'admin' ? '/' : '/jobs', { replace: true });
  };
  const social = useMutation({
    mutationFn: async (input: { provider: LoginProvider; code?: string; state?: string }) => {
      if (input.code && input.state) return api.auth.finish(input.provider, input.code, input.state);
      const { url } = await api.auth.start(input.provider);
      window.location.assign(url);
    },
    onSuccess: data => { if (data) enter(data); },
    onError: error => setSocialError(error.message),
  });
  const { mutate: handleSocial } = social;
  useEffect(() => {
    if (!provider || handled.current) return;
    handled.current = true;
    const params = new URLSearchParams(location.search);
    const code = params.get('code');
    const state = params.get('state');
    navigate('/login', { replace: true });
    if ((provider === 'google' || provider === 'telegram') && code && state && !params.has('error')) {
      handleSocial({ provider, code, state });
    } else setSocialError('Вход отменён. Выберите способ входа ещё раз.');
  }, [provider, location.search, navigate, handleSocial]);

  const mutation = useMutation({
    mutationFn: (action: 'submit' | 'resend'): Promise<TokenResponse | RegisterResponse> => {
      if (challenge) return action === 'resend'
        ? api.auth.resend(challenge.challenge_id)
        : api.auth.verify(challenge.challenge_id, code);
      return mode === 'register'
        ? api.auth.register({ email: email.trim(), password, username: username.trim() || undefined })
        : api.auth.login({ email: email.trim(), password });
    },
    onSuccess: (data) => {
      if ('access_token' in data) return enter(data);
      setChallenge(data);
      setRemaining(data.resend_after);
      setPassword('');
      setCode('');
      setVisible(false);
    },
    onError: (error, action) => {
      if (action === 'resend' && error instanceof ApiError && [410, 503].includes(error.status)) {
        setChallenge(null);
        setCode('');
      }
    },
  });
  useEffect(() => {
    if (!challenge) return;
    const until = Date.now() + challenge.resend_after * 1000;
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((until - Date.now()) / 1000));
      setRemaining(seconds);
      if (!seconds) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [challenge]);

  const busy = mutation.isPending || social.isPending;
  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    if (busy || (challenge ? code.length !== 6 : !email.trim() || !password)) return;
    setSocialError('');
    mutation.mutate('submit');
  };

  const isLogin = mode === 'login';

  return (
    <main className="login-page">
      <section className="login-panel" aria-labelledby="login-title">
        <h1 id="login-title">{challenge ? 'Проверьте почту' : isLogin ? 'Вход в JobFlow' : 'Регистрация'}</h1>
        <p className="login-subtitle">
          {challenge ? <>Код отправлен на <strong>{email.trim()}</strong>. Он действует {challenge.expires_in / 60} минут.</>
            : isLogin ? 'Вакансии из Telegram в одной ленте' : 'Подтвердите почту кодом из письма'}
        </p>
        {!challenge && available.length > 0 && <>
          <div className="login-providers">
            {available.map(name => {
              const label = name === 'google' ? 'Google' : 'Telegram';
              return <button key={name} type="button" disabled={busy} aria-label={'Продолжить через ' + label}
                onClick={() => { mutation.reset(); setSocialError(''); handleSocial({ provider: name }); }}>
                {name === 'google' ? <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path fill="#4285f4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92a5.06 5.06 0 0 1-2.2 3.32v2.76h3.57c2.09-1.93 3.27-4.77 3.27-8.09Z"/>
                  <path fill="#34a853" d="M12 23c2.97 0 5.46-.98 7.29-2.66l-3.57-2.76c-.99.66-2.25 1.05-3.72 1.05a6.6 6.6 0 0 1-6.2-4.56H2.12v2.84A11 11 0 0 0 12 23Z"/>
                  <path fill="#fbbc05" d="M5.8 14.07a6.66 6.66 0 0 1 0-4.14V7.09H2.12a11 11 0 0 0 0 9.82Z"/>
                  <path fill="#ea4335" d="M12 5.37c1.62 0 3.06.55 4.2 1.64l3.15-3.15A10.57 10.57 0 0 0 12 1a11 11 0 0 0-9.88 6.09L5.8 9.93A6.6 6.6 0 0 1 12 5.37Z"/>
                </svg> : <svg viewBox="0 0 24 24" aria-hidden="true">
                  <circle cx="12" cy="12" r="12" fill="#2aabee"/>
                  <path fill="white" d="M5 11.7 18 6.6q1-.3.8 1l-2 10q-.2 1.1-1.3.4l-5-3.7q-.6-.4.1-1l5-4.6q.4-.4-.2-.2L8.8 13l-3.7-1q-.6-.2-.1-.3Z"/>
                </svg>}
                {label}
              </button>;
            })}
          </div>
          <div className="login-divider">или по почте</div>
        </>}
        <form className="login-form" onSubmit={submit}>
          {challenge ? <>
            <div className="login-field">
              <Input id="email-code" autoFocus required readOnly={busy} inputMode="numeric" autoComplete="one-time-code"
                maxLength={6} pattern="[0-9]{6}" value={code} placeholder=" "
                onChange={e => setCode(e.target.value.replace(/[^0-9]/g, '').slice(0, 6))} />
              <label htmlFor="email-code">Код из письма</label>
            </div>
            <button type="button" className="login-resend" disabled={busy || remaining > 0}
              onClick={() => mutation.mutate('resend')}>
              {remaining ? 'Отправить ещё раз через ' + remaining + ' с' : 'Отправить код ещё раз'}
            </button>
          </> : <>
          {!isLogin && (
            <div className="login-field">
              <Input id="login-username" data-testid="register-username" value={username} maxLength={80} readOnly={busy}
                onChange={(e) => setUsername(e.target.value)} placeholder=" " autoComplete="username" />
              <label htmlFor="login-username">Имя пользователя (необязательно)</label>
            </div>
          )}
          <div className="login-field">
            <Input id="login-email" data-testid="login-email" type="email" required value={email} readOnly={busy}
              onChange={(e) => setEmail(e.target.value)} placeholder=" " autoComplete="email" />
            <label htmlFor="login-email">Электронная почта</label>
          </div>
          <div className="login-field">
            <Input key={mode} id="login-password" data-testid="login-password" type={visible ? 'text' : 'password'}
              minLength={isLogin ? undefined : 8} maxLength={128} required value={password} readOnly={busy}
              onChange={(e) => setPassword(e.target.value)} placeholder=" "
              aria-describedby={isLogin ? undefined : 'password-hint'}
              autoComplete={isLogin ? 'current-password' : 'new-password'} />
            <label htmlFor="login-password">Пароль</label>
            <button type="button" className="login-reveal"
              aria-label={visible ? 'Скрыть пароль' : 'Показать пароль'} onClick={() => setVisible(!visible)}>
              {visible ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
            </button>
          </div>
          {!isLogin && <p id="password-hint">Не менее 8 символов</p>}
          </>}
          {(mutation.error || socialError) && (
            <div role="alert" data-testid="login-error">{mutation.error?.message || socialError}</div>
          )}
          <Button type="submit" data-testid="login-submit" className="login-submit"
            disabled={busy || (!!challenge && code.length !== 6)}>
            {busy ? 'Подождите…' : challenge ? 'Подтвердить и войти' : isLogin ? 'Войти' : 'Получить код'}
          </Button>
        </form>
        {(methods?.email || !isLogin) && <button
          type="button"
          disabled={busy}
          data-testid="login-toggle-mode"
          className="login-toggle"
          onClick={() => {
            setPassword('');
            setVisible(false);
            setCode('');
            setChallenge(null);
            if (!challenge) setMode(isLogin ? 'register' : 'login');
            setSocialError('');
            mutation.reset();
          }}
        >
          {challenge ? <span>Изменить данные</span> : <>
            {isLogin ? 'Нет аккаунта? ' : 'Уже есть аккаунт? '}
            <span>{isLogin ? 'Зарегистрироваться' : 'Войти'}</span>
          </>}
        </button>}
      </section>
      <LoginArt />
    </main>
  );
}

