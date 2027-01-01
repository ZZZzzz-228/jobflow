import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, KeyRound, LogOut, Save, Send, QrCode, Smartphone } from 'lucide-react';
import { api, getApiBase, type Settings, type TelegramStep } from '../lib/api';
import { getDesktopApiBase, isTauri, setDesktopApiBase } from '../lib/desktop';
import { useAuth } from '../hooks/useAuth';
import { useTheme, type ThemeMode } from '../hooks/theme';
import { Badge, Button, Card, CardHeader, ConfirmDialog, ErrorBanner, Field, Input, PageHeader, Select, Skeleton, toneForStatus } from '../components/ui';
import { formatDate, statusLabel } from '../lib/format';

const CURRENCIES = ['RUB', 'USD', 'EUR', 'KZT', 'BYN', 'UAH'];
const TIMEZONES = ['UTC', 'Europe/Moscow', 'Europe/Kaliningrad', 'Europe/Novosibirsk', 'Europe/Yekaterinburg', 'Asia/Krasnoyarsk', 'Asia/Almaty', 'Asia/Tbilisi', 'Asia/Yerevan', 'Asia/Dubai', 'Europe/Berlin', 'Europe/London', 'America/New_York'];

export function SettingsPage() {
  return (
    <div className="space-y-4">
      <PageHeader title="Настройки" description="Профиль, параметры интерфейса, подключение Telegram и адрес API." />
      <div className="grid gap-4 xl:grid-cols-2">
        <TelegramCard />
        <ProfileCard />
        <PreferencesCard />
        <ApiConnectionCard />
      </div>
    </div>
  );
}

function ProfileCard() {
  const { user } = useAuth();
  const queryClient = useQueryClient();
  const [username, setUsername] = useState('');
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (user) setUsername(user.username); }, [user]);
  const mutation = useMutation({
    mutationFn: () => api.auth.updateMe({ username: username.trim() }),
    onSuccess: () => { setSaved(true); void queryClient.invalidateQueries({ queryKey: ['auth', 'me'] }); },
  });
  return (
    <Card>
      <CardHeader title="Профиль" description="Учётная запись и отображаемое имя" />
      <div className="space-y-3 p-4">
        {user ? (
          <>
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <Badge tone={user.role === 'admin' ? 'accent' : 'neutral'}>{user.role}</Badge>
              <span>{user.email || 'Telegram'}</span>
              <span className="text-faint">с {formatDate(user.created_at)}</span>
            </div>
            <Field label="Имя пользователя" htmlFor="profile-username">
              <Input id="profile-username" data-testid="profile-username" value={username} onChange={(e) => { setUsername(e.target.value); setSaved(false); }} />
            </Field>
            {mutation.error && <ErrorBanner message={(mutation.error as Error).message} />}
            <div className="flex items-center gap-2">
              <Button size="sm" data-testid="profile-save" disabled={!username.trim() || mutation.isPending} onClick={() => mutation.mutate()}><Save size={14} /> Сохранить</Button>
              {saved && <span className="text-xs text-ok">Сохранено</span>}
            </div>
          </>
        ) : (
          <Skeleton className="h-20" />
        )}
      </div>
    </Card>
  );
}

function PreferencesCard() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ['settings'], queryFn: () => api.settings.get(), retry: false });
  const { mode: themeMode, setMode } = useTheme();
  const [form, setForm] = useState<Settings | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => { if (query.data) setForm(query.data); }, [query.data]);

  const mutation = useMutation({
    mutationFn: (data: Partial<Settings>) => api.settings.update(data),
    onSuccess: (updated) => { setForm(updated); setSaved(true); void queryClient.invalidateQueries({ queryKey: ['settings'] }); },
  });

  if (query.isLoading) return <Card><CardHeader title="Параметры" /><div className="p-4"><Skeleton className="h-40" /></div></Card>;
  if (query.error) return <Card><CardHeader title="Параметры" /><div className="p-4"><ErrorBanner message={(query.error as Error).message} onRetry={() => void query.refetch()} /></div></Card>;
  if (!form) return null;

  return (
    <Card>
      <CardHeader title="Параметры" description="Часовой пояс, тема, валюта и лимиты интерфейса" />
      <form className="space-y-3 p-4" data-testid="settings-form" onSubmit={(e) => { e.preventDefault(); setSaved(false); mutation.mutate({ ...form, theme: themeMode }); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Часовой пояс" htmlFor="settings-tz">
            <Select id="settings-tz" data-testid="settings-timezone" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
              {Array.from(new Set([form.timezone, ...TIMEZONES])).map((tz) => <option key={tz} value={tz}>{tz}</option>)}
            </Select>
          </Field>
          <Field label="Язык" htmlFor="settings-locale">
            <Select id="settings-locale" value={form.locale} onChange={(e) => setForm({ ...form, locale: e.target.value })}>
              <option value="ru">ru</option>
              <option value="en">en</option>
            </Select>
          </Field>
          <Field label="Тема оформления" htmlFor="settings-theme">
            <Select id="settings-theme" data-testid="settings-theme" value={themeMode} onChange={(e) => setMode(e.target.value as ThemeMode)}>
              <option value="dark">Тёмная</option>
              <option value="light">Светлая</option>
              <option value="system">Как в системе</option>
            </Select>
          </Field>
          <Field label="Валюта по умолчанию" htmlFor="settings-currency">
            <Select id="settings-currency" value={form.default_currency} onChange={(e) => setForm({ ...form, default_currency: e.target.value })}>
              {Array.from(new Set([form.default_currency, ...CURRENCIES])).map((c) => <option key={c} value={c}>{c}</option>)}
            </Select>
          </Field>
          <Field label="Вакансий на странице" htmlFor="settings-page-size" hint="От 10 до 200">
            <Input id="settings-page-size" type="number" min={10} max={200} value={form.jobs_page_size} onChange={(e) => setForm({ ...form, jobs_page_size: Number(e.target.value) || 10 })} />
          </Field>
          <Field label="Минимальная релевантность (0–1)" htmlFor="settings-relevance">
            <Input id="settings-relevance" type="number" min={0} max={1} step={0.05} value={form.min_relevance_score} onChange={(e) => setForm({ ...form, min_relevance_score: Number(e.target.value) || 0 })} />
          </Field>
        </div>
        <label className="inline-flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" className="h-4 w-4 accent-[rgb(var(--accent))]" checked={form.notifications_enabled} onChange={(e) => setForm({ ...form, notifications_enabled: e.target.checked })} />
          Уведомления о новых вакансиях
        </label>
        {mutation.error && <ErrorBanner message={(mutation.error as Error).message} />}
        <div className="flex items-center gap-2">
          <Button type="submit" size="sm" data-testid="settings-save" disabled={mutation.isPending}><Save size={14} /> Сохранить</Button>
          {saved && <span className="text-xs text-ok">Настройки сохранены</span>}
        </div>
      </form>
    </Card>
  );
}

function TelegramCard() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ['telegram', 'status'], queryFn: () => api.telegram.status(), refetchInterval: 15000, retry: false });
  const configured = Boolean(status.data?.app_configured);
  const [manual, setManual] = useState(false);
  const [phoneMode, setPhoneMode] = useState(false);
  const useKeys = !configured || manual;
  const [apiId, setApiId] = useState('');
  const [apiHash, setApiHash] = useState('');
  const [phone, setPhone] = useState('');
  const [flowId, setFlowId] = useState('');
  const [stage, setStage] = useState<string>('idle');
  const [code, setCode] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState<string | null>(null);
  const [confirmLogout, setConfirmLogout] = useState(false);

  useEffect(() => {
    if (status.data?.pending_flow_id && status.data.pending_stage) {
      setFlowId(status.data.pending_flow_id);
      setStage(status.data.pending_stage);
    }
  }, [status.data]);

  const afterStep = (step: TelegramStep) => {
    setStage(step.stage);
    if (step.flow_id) setFlowId(step.flow_id);
    setMessage(step.message || null);
    if (step.stage === 'completed') {
      setManual(false); setPhoneMode(false);
      setApiId(''); setApiHash(''); setPhone(''); setCode(''); setPassword(''); setFlowId('');
    }
    void queryClient.invalidateQueries({ queryKey: ['telegram'] });
  };

  const qr = useMutation({
    mutationFn: api.telegram.startQr,
    gcTime: 0,
    onSuccess: ({ flow_id }) => { setStage('qr_requested'); setFlowId(flow_id); setMessage(null); },
  });
  useEffect(() => {
    if (stage !== 'qr_requested' || !flowId) return;
    let stopped = false;
    let timer: number;
    const check = async () => {
      try {
        const result = await api.telegram.checkQr(flowId);
        if (stopped) return;
        if (result.stage === 'qr_requested') {
          timer = window.setTimeout(check, 1500);
          return;
        }
        qr.reset();
        if (result.stage === 'completed' || result.stage === 'password_requested') {
          afterStep(result);
        } else {
          setStage('idle'); setFlowId('');
          setMessage(result.stage === 'expired' ? 'Срок действия QR-кода истёк. Получите новый.' : 'Не удалось подтвердить вход. Попробуйте ещё раз.');
        }
      } catch (error) {
        if (!stopped) { setStage('idle'); qr.reset(); setMessage((error as Error).message); }
      }
    };
    void check();
    return () => { stopped = true; window.clearTimeout(timer); };
  }, [stage, flowId]);

  const sendCode = useMutation({
    mutationFn: () => api.telegram.sendCode({ ...(useKeys ? { api_id: Number(apiId), api_hash: apiHash.trim() } : {}), phone: phone.trim() }),
    onSuccess: afterStep,
  });
  const verifyCode = useMutation({
    mutationFn: () => api.telegram.verifyCode({ flow_id: flowId, code: code.trim() }),
    onSuccess: (step) => { setCode(''); afterStep(step); },
  });
  const sendPassword = useMutation({
    mutationFn: () => api.telegram.password({ flow_id: flowId, password }),
    onSuccess: (step) => { setPassword(''); afterStep(step); },
  });
  const logout = useMutation({
    mutationFn: () => api.telegram.logout(),
    onError: (error) => { setConfirmLogout(false); setMessage(error.message); },
    onSuccess: (res) => { setConfirmLogout(false); setMessage(res.detail); setStage('idle'); setFlowId(''); void queryClient.invalidateQueries({ queryKey: ['telegram'] }); },
  });

  const authorized = Boolean(status.data?.is_authorized);
  const currentStage = stage === 'idle' && status.data?.pending_stage ? status.data.pending_stage : stage;
  const needsCode = !authorized && ['code_requested', 'failed', 'expired'].includes(currentStage) && Boolean(flowId || status.data?.pending_flow_id);
  const needsPassword = !authorized && currentStage === 'password_requested';


  return (
    <Card>
      <CardHeader
        title="Telegram-аккаунт"
        description="Сбор вакансий из выбранных каналов"
        actions={<Badge data-testid="telegram-status-badge" tone={authorized ? 'ok' : toneForStatus(status.data?.auth_state)}>{authorized ? 'Подключён' : 'Не подключён'}</Badge>}
      />
      <div className="space-y-3 p-4">
        {status.isLoading && <Skeleton className="h-24" />}
        {status.error && <ErrorBanner message={(status.error as Error).message} onRetry={() => void status.refetch()} />}
        {status.data && (
          <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
            <span>Состояние: <b className="text-ink">{statusLabel(status.data.auth_state)}</b></span>
            {authorized && <span>Сбор вакансий: <b className="text-ink">{statusLabel(status.data.collector_status)}</b></span>}
            {status.data.telegram_username && <span>Аккаунт: <b className="text-ink">@{status.data.telegram_username}</b></span>}
            {status.data.phone_masked && <span>Телефон: <b className="text-ink">{status.data.phone_masked}</b></span>}
            {status.data.authorized_at && <span>Авторизован: {formatDate(status.data.authorized_at)}</span>}
          </div>
        )}

        {!status.data ? null : authorized ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="danger" size="sm" data-testid="telegram-logout" onClick={() => setConfirmLogout(true)}><LogOut size={14} /> Отключить аккаунт</Button>
            <span className="text-xs text-muted">При отключении сбор вакансий остановится.</span>
          </div>
        ) : needsPassword ? (
          <form className="space-y-3" data-testid="telegram-password-form" onSubmit={(e) => { e.preventDefault(); if (password) sendPassword.mutate(); }}>
            <div className="text-xs text-muted">На аккаунте включена двухфакторная аутентификация. Введите облачный пароль.</div>
            <Field label="Пароль 2FA" htmlFor="tg-password" error={(sendPassword.error || verifyCode.error) ? ((sendPassword.error || verifyCode.error) as Error).message : undefined}>
              <Input id="tg-password" data-testid="telegram-password-input" type="password" autoComplete="off" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="Пароль" />
            </Field>
            <Button type="submit" size="sm" data-testid="telegram-password-submit" disabled={!password || sendPassword.isPending}><KeyRound size={14} /> Отправить пароль</Button>
            <Button variant="ghost" size="sm" onClick={() => { setStage('idle'); setPassword(''); setFlowId(''); sendPassword.reset(); }}>Начать заново</Button>
          </form>
        ) : needsCode ? (
          <form className="space-y-3" data-testid="telegram-code-form" onSubmit={(e) => { e.preventDefault(); if (code.trim()) verifyCode.mutate(); }}>
            <div className="text-xs text-muted">Код подтверждения отправлен в приложение Telegram (или SMS). Введите его ниже.</div>
            <Field label="Код подтверждения" htmlFor="tg-code">
              <Input id="tg-code" data-testid="telegram-code-input" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="12345" />
            </Field>
            {(verifyCode.error || sendCode.error) && <ErrorBanner message={(verifyCode.error || sendCode.error as Error).message} />}
            <div className="flex flex-wrap gap-2">
              <Button type="submit" size="sm" data-testid="telegram-code-submit" disabled={!code.trim() || verifyCode.isPending}><CheckCircle2 size={14} /> Подтвердить код</Button>
              <Button variant="ghost" size="sm" onClick={() => { setStage('idle'); setFlowId(''); sendCode.reset(); verifyCode.reset(); }}>Начать заново</Button>
            </div>
          </form>
        ) : configured && !phoneMode ? (
          <div className="space-y-3 text-sm">
            {stage === 'qr_requested' && qr.data ? (
              <>
                <img className="mx-auto size-56 max-w-full bg-white" src={qr.data.image} alt="QR-код для подключения Telegram" />
                <p>В Telegram на телефоне откройте «Настройки» → «Устройства» → «Подключить устройство» и отсканируйте код. Никому его не пересылайте.</p>
              </>
            ) : (
              <div className="flex flex-wrap gap-2">
                <Button onClick={() => qr.mutate()} disabled={qr.isPending}><QrCode />{qr.isPending ? 'Получаем код…' : 'Подключить по QR-коду'}</Button>
                <Button variant="outline" disabled={qr.isPending} onClick={() => { setPhoneMode(true); setMessage(null); qr.reset(); }}><Smartphone />По номеру телефона</Button>
              </div>
            )}
            {qr.error && <ErrorBanner message={qr.error.message} />}
          </div>
        ) : (
          <form className="space-y-3" data-testid="telegram-credentials-form" onSubmit={(e) => { e.preventDefault(); sendCode.mutate(); }}>
            {useKeys && <>
              <p className="text-sm text-muted">Для первого подключения укажите данные приложения с <a href="https://my.telegram.org/apps" target="_blank" rel="noopener noreferrer" className="text-accent underline">my.telegram.org</a>. Сервер сохранит их для следующих входов.</p>
              <div className="grid gap-3 sm:grid-cols-2">
              <Field label="API ID" htmlFor="tg-api-id">
                <Input id="tg-api-id" data-testid="telegram-api-id" type="number" min={1} inputMode="numeric" autoComplete="off" value={apiId} onChange={(e) => setApiId(e.target.value)} placeholder="1234567" />
              </Field>
              <Field label="API Hash" htmlFor="tg-api-hash">
                <Input id="tg-api-hash" data-testid="telegram-api-hash" type="password" autoComplete="off" value={apiHash} onChange={(e) => setApiHash(e.target.value)} placeholder="32 hex-символа" />
              </Field>
              </div>
            </>}
            <Field label="Номер телефона" htmlFor="tg-phone" hint="В международном формате, например +79001234567">
              <Input id="tg-phone" data-testid="telegram-phone" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="+7 900 000-00-00" />
            </Field>
            {sendCode.error && <ErrorBanner message={(sendCode.error as Error).message} />}
            <Button type="submit" size="sm" data-testid="telegram-send-code" disabled={(useKeys && (!apiId || !apiHash.trim())) || !phone.trim() || sendCode.isPending}><Send size={14} /> {sendCode.isPending ? 'Отправка…' : 'Получить код'}</Button>
            {configured && <Button variant="ghost" size="sm" disabled={sendCode.isPending} onClick={() => { setPhoneMode(false); setManual(false); sendCode.reset(); }}>Войти по QR</Button>}
            {configured && !manual && sendCode.error && <Button variant="ghost" size="sm" onClick={() => setManual(true)}>Заменить ключи приложения</Button>}
          </form>
        )}

        {message && <div role="status" data-testid="telegram-message" className="rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted">{message}</div>}
        {status.data && <div className="text-sm text-muted">
          {status.data.paused && authorized ? <a href="/monitoring" className="text-accent">Сбор приостановлен. Возобновить в мониторинге →</a>
            : status.data.auto_collect ? 'Сбор вакансий запускается автоматически после подключения Telegram.' : 'Автозапуск отключён на сервере.'}
          {authorized && !status.data.active_sources && <a className="mt-2 block text-accent" href="/sources">Добавить или активировать канал →</a>}
        </div>}
      </div>

      <ConfirmDialog
        open={confirmLogout}
        title="Отключить Telegram-аккаунт?"
        message="JobFlow остановит сбор и удалит локальную сессию. Данные приложения останутся для следующего подключения."
        confirmLabel="Отключить"
        loading={logout.isPending}
        onCancel={() => setConfirmLogout(false)}
        onConfirm={() => logout.mutate()}
      />
    </Card>
  );
}

function ApiConnectionCard() {
  const [baseUrl, setBaseUrl] = useState(getApiBase());
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void getDesktopApiBase().then((value) => { if (value) setBaseUrl(value); });
  }, []);

  const apply = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    const cleaned = baseUrl.trim().replace(/\/$/, '');
    if (cleaned && !/^https?:\/\/[^\s]+$/i.test(cleaned)) {
      setError('Адрес должен начинаться с http:// или https://');
      return;
    }
    await setDesktopApiBase(cleaned);
    setBaseUrl(cleaned);
    setSaved(true);
  };

  return (
    <Card>
      <CardHeader title="Подключение к API" description={isTauri() ? 'Desktop-приложение: локальный или удалённый backend' : 'Веб-режим: адрес backend API'} />
      <form className="space-y-3 p-4" data-testid="api-base-form" onSubmit={apply}>
        <Field label="Базовый URL API" htmlFor="api-base-url" hint="Пусто — тот же домен (/api). В Tauri укажите http://127.0.0.1:8000 или адрес VPS." error={error ?? undefined}>
          <Input id="api-base-url" data-testid="api-base-url" value={baseUrl} onChange={(e) => { setBaseUrl(e.target.value); setSaved(false); }} placeholder="http://127.0.0.1:8000" />
        </Field>
        <div className="flex items-center gap-2">
          <Button type="submit" size="sm" data-testid="api-base-save"><Save size={14} /> Сохранить адрес</Button>
          {saved && <span className="text-xs text-ok">Адрес сохранён</span>}
        </div>
        <p className="text-xs text-muted">В браузере запросы идут на текущий origin через nginx/Vite proxy. При смене адреса токены текущей сессии могут потребовать повторного входа.</p>
      </form>
    </Card>
  );
}

