import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, Play, RefreshCw, Square, Wifi, WifiOff } from 'lucide-react';
import { api } from '../lib/api';
import { openEventSocket } from '../lib/ws';
import { Badge, Button, Card, CardHeader, EmptyState, ErrorBanner, Field, Input, PageHeader, Select, Skeleton, StatCard, toneForStatus } from '../components/ui';
import { formatDate, formatNumber, formatRelative, statusLabel } from '../lib/format';

export function MonitoringPage() {
  const queryClient = useQueryClient();
  const [level, setLevel] = useState('');
  const [component, setComponent] = useState('');
  const [logLimit, setLogLimit] = useState(50);
  const [notice, setNotice] = useState<string | null>(null);
  const [wsState, setWsState] = useState<'connecting' | 'open' | 'closed'>('closed');

  const status = useQuery({ queryKey: ['parser', 'status'], queryFn: () => api.parser.status(), refetchInterval: 5000, retry: false });
  const logs = useQuery({ queryKey: ['parser', 'logs', level, component, logLimit], queryFn: () => api.parser.logs({ level: level || undefined, component: component.trim() || undefined, limit: logLimit }), refetchInterval: 10000, retry: false });

  useEffect(() => {
    const close = openEventSocket({
      onStatusChange: setWsState,
      onEvent: (event) => {
        if (event.type.startsWith('collector') || event.type.startsWith('job')) {
          void queryClient.invalidateQueries({ queryKey: ['parser'] });
        }
      },
    });
    return close;
  }, [queryClient]);

  const start = useMutation({
    mutationFn: () => api.parser.start(),
    onSuccess: (result) => {
      const hint = !result.enqueued && result.command ? ` Локальный запуск: ${result.command}` : '';
      setNotice(`${result.message}.${hint}`);
      void queryClient.invalidateQueries({ queryKey: ['parser'] });
    },
    onError: (e) => setNotice((e as Error).message),
  });
  const stop = useMutation({
    mutationFn: () => api.parser.stop(),
    onSuccess: (result) => { setNotice(result.message); void queryClient.invalidateQueries({ queryKey: ['parser'] }); },
    onError: (e) => setNotice((e as Error).message),
  });

  const retry = useMutation({
    mutationFn: api.parser.retry,
    onSuccess: result => { setNotice('Возвращено в очередь ' + result.retried); void status.refetch(); },
    onError: e => setNotice(e.message),
  });
  const data = status.data;
  const collector = data?.collector;

  return (
    <div>
      <PageHeader
        title="Мониторинг"
        description="Состояние Telegram Collector, backend, очереди задач и последние ошибки."
        actions={
          <>
            <Button variant="secondary" size="sm" data-testid="parser-start" disabled={start.isPending} onClick={() => start.mutate()}><Play size={14} /> Запустить Collector</Button>
            <Button variant="danger" size="sm" data-testid="parser-stop" disabled={stop.isPending || !collector || ['stopped', 'stopping'].includes(collector.status)} onClick={() => stop.mutate()}><Square size={13} /> Остановить</Button>
            <Button variant="ghost" size="sm" data-testid="monitoring-refresh" onClick={() => { void status.refetch(); void logs.refetch(); }}><RefreshCw size={14} /></Button>
          </>
        }
      />

      <div className="mb-3 flex flex-wrap items-center gap-3 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5" data-testid="ws-status">
          {wsState === 'open' ? <Wifi size={14} className="text-ok" /> : <WifiOff size={14} className="text-faint" />}
          Live-события: {wsState === 'open' ? 'подключено' : wsState === 'connecting' ? 'подключение…' : 'offline (polling)'}
        </span>
        {data && <span>Автообновление: каждые 5 с · {formatDate(data.last_import_at ? data.last_import_at : undefined)}</span>}
      </div>

      {notice && <div role="status" data-testid="parser-notice" className="mb-3 rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted">{notice}</div>}
      {status.error && <div className="mb-3"><ErrorBanner message={(status.error as Error).message} onRetry={() => void status.refetch()} /></div>}

      {status.isLoading && <div className="mb-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24" />)}</div>}

      {data && collector && (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard testId="collector-status-card" label="Collector" value={<span className="inline-flex items-center gap-2"><Badge tone={toneForStatus(collector.status)}>{statusLabel(collector.status)}</Badge>{collector.is_stale && <Badge tone="danger">stale</Badge>}</span>} hint={`Режим: ${collector.worker_mode || '—'} · инстанс ${collector.instance_id ? collector.instance_id.slice(0, 8) : '—'}`} icon={<Activity size={16} />} />
            <StatCard label="Обработано сообщений" value={formatNumber(collector.messages_processed)} hint={`Сегодня: ${formatNumber(collector.messages_today)} · Найдено вакансий: ${formatNumber(collector.jobs_found)}`} />
            <StatCard label="Последнее сообщение" value={formatRelative(collector.last_message_at)} hint={collector.last_message_at ? formatDate(collector.last_message_at) : 'Ещё не приходило'} />
            <StatCard label="Последний импорт" value={formatRelative(collector.last_import_at)} hint={collector.last_import_at ? formatDate(collector.last_import_at) : 'Импорта не было'} />
          </div>

          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card className="lg:col-span-2">
              <CardHeader title="Telegram Collector" description="Подробное состояние воркера" actions={<Badge tone={toneForStatus(collector.auth_state)}>{collector.auth_state === 'authorized' ? 'авторизован' : collector.auth_state}</Badge>} />
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2 px-4 py-3 text-xs sm:grid-cols-3">
                <Detail label="Статус" value={statusLabel(collector.status)} />
                <Detail label="Аккаунт" value={collector.telegram_username ? '@' + collector.telegram_username : '—'} />
                <Detail label="Телефон" value={collector.telegram_phone_masked || '—'} />
                <Detail label="Старт" value={formatDate(collector.started_at)} />
                <Detail label="Heartbeat" value={formatRelative(collector.last_heartbeat_at)} />
                <Detail label="Активные источники" value={formatNumber(collector.active_sources)} />
                <Detail label="Ожидают обработки" value={data.queue.pending == null ? '—' : formatNumber(data.queue.pending)} />
                <Detail label="Ожидание старейшего сообщения" value={data.queue.lag_seconds == null ? '—' : data.queue.lag_seconds + ' с'} />
                <Detail label="Не обработаны после пяти попыток" value={data.queue.failed == null ? '—' : formatNumber(data.queue.failed)} />
                {!!data.queue.failed && <Button disabled={retry.isPending} onClick={() => retry.mutate()}>Повторить обработку</Button>}
                <Detail label="FloodWait до" value={collector.flood_wait_until ? formatDate(collector.flood_wait_until) : '—'} />
                <Detail label="Последнее переподключение" value={formatDate(collector.last_reconnect_at)} />
              </dl>
              {(collector.last_error || data.hints.length > 0) && (
                <div className="space-y-1.5 border-t border-line px-4 py-3 text-xs">
                  {collector.last_error && <div data-testid="collector-error" className="rounded-md border border-danger/40 bg-danger/10 px-2.5 py-1.5 text-danger">Ошибка ({formatDate(collector.last_error_at)}): {collector.last_error}</div>}
                  {data.hints.map((hint) => <div key={hint} className="text-muted">• {hint}</div>)}
                </div>
              )}
            </Card>

            <Card>
              <CardHeader title="Backend и очередь" />
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-4 py-3 text-xs">
                <Detail label="Backend" value={data.backend.status} />
                <Detail label="Версия" value={data.backend.version} />
                <Detail label="БД" value={data.backend.database} />
                <Detail label="Redis" value={data.backend.redis} />
                <Detail label="ARQ очередь" value={data.queue.enabled ? 'включена' : 'выключена'} />
                <Detail label="Длина очереди" value={data.queue.size != null ? formatNumber(data.queue.size) : '—'} />
              </dl>
              <div className="border-t border-line px-4 py-3 text-xs text-muted">
                {data.errors_recent.length === 0 ? 'Ошибок в журнале нет.' : `Ошибок/предупреждений: ${data.errors_recent.length}`}
              </div>
            </Card>
          </div>
        </>
      )}

      <Card className="mt-4">
        <div className="flex flex-wrap items-end gap-3 border-b border-line p-4">
          <div className="mr-auto">
            <h3 className="text-sm font-semibold text-ink">Журнал парсера</h3>
            <p className="mt-0.5 text-xs text-muted">События обработки сообщений, фильтрации и ошибок</p>
          </div>
          <Field label="Уровень" htmlFor="logs-level" className="w-36">
            <Select id="logs-level" data-testid="logs-level" value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="">Все</option>
              <option value="debug">debug</option>
              <option value="info">info</option>
              <option value="warning">warning</option>
              <option value="error">error</option>
            </Select>
          </Field>
          <Field label="Компонент" htmlFor="logs-component" className="w-40">
            <Input id="logs-component" data-testid="logs-component" placeholder="parser, discovery…" value={component} onChange={(e) => setComponent(e.target.value)} />
          </Field>
          <Field label="Лимит" htmlFor="logs-limit" className="w-28">
            <Select id="logs-limit" value={logLimit} onChange={(e) => setLogLimit(Number(e.target.value))}>
              {[25, 50, 100, 200, 500].map((n) => <option key={n} value={n}>{n}</option>)}
            </Select>
          </Field>
        </div>
        {logs.error && <div className="p-4"><ErrorBanner message={(logs.error as Error).message} onRetry={() => void logs.refetch()} /></div>}
        <div className="overflow-x-auto">
          <table data-testid="parser-logs-table" className="w-full min-w-[860px] text-left text-xs">
            <thead className="border-b border-line bg-elevated/60 text-muted">
              <tr><th className="px-4 py-2">Время</th><th className="px-2 py-2">Уровень</th><th className="px-2 py-2">Компонент</th><th className="px-2 py-2">Событие</th><th className="px-2 py-2">Сообщение</th><th className="px-2 py-2 text-right">ID вакансии</th></tr>
            </thead>
            <tbody className="divide-y divide-line">
              {logs.isLoading && [0, 1, 2].map((i) => <tr key={i}><td colSpan={6} className="px-4 py-3"><Skeleton className="h-6" /></td></tr>)}
              {!logs.isLoading && (logs.data?.length ?? 0) === 0 && <tr><td colSpan={6}><EmptyState testId="logs-empty" title="Записей нет" description="Логи появятся после обработки сообщений или запуска Discovery." /></td></tr>}
              {logs.data?.map((log) => (
                <tr key={log.id} data-testid="parser-log-row" className={log.level === 'error' ? 'bg-danger/5' : undefined}>
                  <td className="whitespace-nowrap px-4 py-2 text-muted">{formatDate(log.created_at)}</td>
                  <td className="px-2 py-2"><Badge tone={log.level === 'error' ? 'danger' : log.level === 'warning' ? 'warn' : 'neutral'}>{log.level}</Badge></td>
                  <td className="px-2 py-2 text-muted">{log.component}</td>
                  <td className="px-2 py-2 font-medium text-ink">{log.event}</td>
                  <td className="max-w-md px-2 py-2 text-muted">{log.message || '—'}</td>
                  <td className="tnum px-2 py-2 text-right text-muted">{log.job_id ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

function Detail({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div>
      <dt className="text-faint">{label}</dt>
      <dd className="mt-0.5 truncate font-medium text-ink">{value}</dd>
    </div>
  );
}

