import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ExternalLink, MessageSquare, Pause, Pencil, Play, Plus, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';
import { api, type Source, type SourceMessage } from '../lib/api';
import {
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  Modal,
  PageHeader,
  Select,
  Skeleton,
  Textarea,
  toneForStatus,
} from '../components/ui';
import { formatDate, formatNumber, safeExternalUrl, SOURCE_STATUS_LABELS, statusLabel } from '../lib/format';

export function SourcesPage() {
  const queryClient = useQueryClient();
  const [username, setUsername] = useState('');
  const [initialDays, setInitialDays] = useState('7');
  const [statusFilter, setStatusFilter] = useState('');
  const [query, setQuery] = useState('');
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [editSource, setEditSource] = useState<Source | null>(null);
  const [messagesSource, setMessagesSource] = useState<Source | null>(null);
  const [statsSource, setStatsSource] = useState<Source | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<Source | null>(null);

  const params = { status: statusFilter || undefined, q: query.trim() || undefined };
  const sources = useQuery({ queryKey: ['sources', params], queryFn: () => api.sources.list(params), retry: false });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ['sources'] });
    void queryClient.invalidateQueries({ queryKey: ['parser'] });
    void queryClient.invalidateQueries({ queryKey: ['telegram'] });
  };

  const create = useMutation({
    mutationFn: () => api.sources.create({ username: username.trim(), initial_import_days: Number(initialDays) }),
    onSuccess: (created) => {
      setUsername('');
      setFormError(null);
      setNotice(`Источник @${created.username} добавлен. Нажмите «Активировать», чтобы загрузить историю за ${created.initial_import_days} дн.`);
      invalidate();
    },
    onError: (error) => setFormError((error as Error).message),
  });

  const pause = useMutation({ mutationFn: (id: number) => api.sources.pause(id), onSuccess: () => { setNotice('Источник приостановлен'); invalidate(); }, onError: (e) => setNotice((e as Error).message) });
  const resume = useMutation({ mutationFn: (id: number) => api.sources.resume(id), onSuccess: () => { setNotice('Источник активирован'); invalidate(); }, onError: (e) => setNotice((e as Error).message) });
  const remove = useMutation({
    mutationFn: (id: number) => api.sources.remove(id),
    onSuccess: () => { setDeleteTarget(null); setNotice('Источник удалён'); invalidate(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const check = useMutation({
    mutationFn: (id: number) => api.sources.check(id),
    onSuccess: (result) => setNotice(`@${result.id}: ${result.detail}`),
    onError: (e) => setNotice((e as Error).message),
  });

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    setFormError(null);
    if (!username.trim()) {
      setFormError('Укажите @username или ссылку t.me/...');
      return;
    }
    create.mutate();
  };

  return (
    <div>
      <PageHeader title="Источники" description="Telegram-группы и каналы, из которых Collector собирает сообщения." />

      <Card className="mb-4">
        <div className="p-4">
          <form data-testid="add-source-form" onSubmit={submit} className="grid gap-3 sm:grid-cols-[1fr_160px_auto] sm:items-end">
            <Field label="Username или ссылка" htmlFor="add-source-input" hint="Например, @pythonjobs или https://t.me/pythonjobs" error={formError ?? undefined}>
              <Input
                id="add-source-input"
                data-testid="add-source-input"
                placeholder="@username или t.me/..."
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                disabled={create.isPending}
                autoComplete="off"
              />
            </Field>
            <Field label="История, дней" htmlFor="add-source-days" hint="При первом сборе (1–30)">
              <Select id="add-source-days" data-testid="add-source-days" value={initialDays} onChange={(e) => setInitialDays(e.target.value)}>
                {[1, 3, 7, 14, 30].map((days) => <option key={days} value={days}>{days}</option>)}
              </Select>
            </Field>
            <Button type="submit" data-testid="add-source-submit" disabled={create.isPending}>
              <Plus size={15} /> {create.isPending ? 'Добавление…' : 'Добавить источник'}
            </Button>
          </form>
        </div>
      </Card>

      {notice && <div role="status" className="mb-3 rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted">{notice}</div>}

      <div className="mb-3 flex flex-wrap items-end gap-3">
        <Field label="Поиск" htmlFor="sources-search" className="w-full sm:w-64">
          <Input id="sources-search" data-testid="sources-search" placeholder="username или название" value={query} onChange={(e) => setQuery(e.target.value)} />
        </Field>
        <Field label="Статус" htmlFor="sources-status" className="w-44">
          <Select id="sources-status" data-testid="sources-status-filter" value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
            <option value="">Все статусы</option>
            {Object.entries(SOURCE_STATUS_LABELS).filter(([k]) => k !== 'deleted').map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </Select>
        </Field>
        <Button variant="ghost" size="sm" onClick={() => { setQuery(''); setStatusFilter(''); }}>Сбросить</Button>
      </div>

      {sources.error && <div className="mb-3"><ErrorBanner message={(sources.error as Error).message} onRetry={() => void sources.refetch()} /></div>}

      <Card>
        <div className="overflow-x-auto">
          <table data-testid="sources-table" className="w-full min-w-[1000px] text-left text-sm">
            <thead className="border-b border-line bg-elevated/60 text-xs text-muted">
              <tr>
                <th className="px-4 py-2">Источник</th>
                <th className="px-2 py-2">Статус</th>
                <th className="px-2 py-2">Тип</th>
                <th className="px-2 py-2 text-right">Сообщения</th>
                <th className="px-2 py-2 text-right">Вакансии</th>
                <th className="px-2 py-2">Последнее сообщение</th>
                <th className="px-4 py-2 text-right">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {sources.isLoading && [0, 1, 2].map((i) => <tr key={i}><td colSpan={7} className="px-4 py-3"><Skeleton className="h-8" /></td></tr>)}
              {!sources.isLoading && (sources.data?.items.length ?? 0) === 0 && (
                <tr><td colSpan={7}><EmptyState testId="sources-empty" title="Источников пока нет" description="Добавьте публичный канал или группу по username либо ссылке t.me." /></td></tr>
              )}
              {sources.data?.items.map((source) => {
                const link = safeExternalUrl(source.link || `https://t.me/${source.username}`);
                return (
                  <tr key={source.id} data-testid="source-row" className="hover:bg-elevated/50">
                    <td className="px-4 py-2">
                      <div className="font-medium text-ink">{source.title || '@' + source.username}</div>
                      <div className="flex items-center gap-1 text-xs text-muted">
                        {link ? <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-accent">@{source.username}<ExternalLink size={11} /></a> : <span>@{source.username}</span>}
                        <span className="text-faint">· история {source.initial_import_days} дн.</span>
                      </div>
                      {source.last_error && <div className="mt-1 max-w-md text-xs text-danger">{source.last_error}</div>}
                    </td>
                    <td className="px-2 py-2"><Badge tone={toneForStatus(source.status)}>{statusLabel(source.status)}</Badge></td>
                    <td className="px-2 py-2 text-xs text-muted">{source.source_type}</td>
                    <td className="tnum px-2 py-2 text-right text-xs">{formatNumber(source.messages_total)}</td>
                    <td className="tnum px-2 py-2 text-right text-xs">{formatNumber(source.jobs_total)}</td>
                    <td className="whitespace-nowrap px-2 py-2 text-xs text-muted">{formatDate(source.last_message_at)}</td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap justify-end gap-1">
                        {source.status === 'paused' || source.status === 'pending' ? (
                          <Button variant="ghost" size="sm" data-testid="source-resume" title={source.status === 'pending' ? 'Активировать' : 'Возобновить'} aria-label={source.status === 'pending' ? 'Активировать источник' : 'Возобновить источник'} onClick={() => resume.mutate(source.id)}><Play size={13} />{source.status === 'pending' ? 'Активировать' : 'Возобновить'}</Button>
                        ) : (
                          <Button variant="ghost" size="sm" data-testid="source-pause" title="Приостановить" aria-label="Приостановить источник" disabled={source.status !== 'active'} onClick={() => pause.mutate(source.id)}><Pause size={13} /></Button>
                        )}
                        <Button variant="ghost" size="sm" data-testid="source-check" title="Проверить доступность" aria-label="Проверить доступность" disabled={check.isPending} onClick={() => check.mutate(source.id)}><ShieldCheck size={14} /></Button>
                        <Button variant="ghost" size="sm" data-testid="source-messages" title="Последние сообщения" aria-label="Последние сообщения" onClick={() => setMessagesSource(source)}><MessageSquare size={14} /></Button>
                        <Button variant="ghost" size="sm" data-testid="source-stats" title="Статистика" aria-label="Статистика источника" onClick={() => setStatsSource(source)}><RefreshCw size={13} /></Button>
                        <Button variant="ghost" size="sm" data-testid="source-edit" title="Редактировать" aria-label="Редактировать источник" onClick={() => setEditSource(source)}><Pencil size={13} /></Button>
                        <Button variant="ghost" size="sm" data-testid="source-delete" title="Удалить" aria-label="Удалить источник" onClick={() => setDeleteTarget(source)}><Trash2 size={14} /></Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Card>

      {editSource && <EditSourceModal source={editSource} onClose={() => setEditSource(null)} onSaved={invalidate} />}
      {messagesSource && <MessagesModal source={messagesSource} onClose={() => setMessagesSource(null)} />}
      {statsSource && <StatsModal source={statsSource} onClose={() => setStatsSource(null)} />}
      <ConfirmDialog
        open={deleteTarget !== null}
        title="Удалить источник?"
        message={deleteTarget ? `Источник @${deleteTarget.username} будет мягко удалён и перестанет обрабатываться Collector.` : ''}
        confirmLabel="Удалить"
        loading={remove.isPending}
        onCancel={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && remove.mutate(deleteTarget.id)}
      />
    </div>
  );
}

function EditSourceModal({ source, onClose, onSaved }: { source: Source; onClose: () => void; onSaved: () => void }) {
  const [title, setTitle] = useState(source.title ?? '');
  const [description, setDescription] = useState(source.description ?? '');
  const [days, setDays] = useState(String(source.initial_import_days));
  const mutation = useMutation({
    mutationFn: () => api.sources.update(source.id, { title: title.trim() || null, description: description.trim() || null, initial_import_days: Number(days) }),
    onSuccess: () => { onSaved(); onClose(); },
  });
  return (
    <Modal title={`Источник @${source.username}`} onClose={onClose} footer={<><Button variant="ghost" size="sm" onClick={onClose}>Отмена</Button><Button size="sm" disabled={mutation.isPending} onClick={() => mutation.mutate()} data-testid="source-edit-save">Сохранить</Button></>}>
      <div className="space-y-3">
        <Field label="Название" htmlFor="edit-source-title"><Input id="edit-source-title" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
        <Field label="Описание" htmlFor="edit-source-desc"><Textarea id="edit-source-desc" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
        <Field label="История при первом сборе, дней" htmlFor="edit-source-days">
          <Input id="edit-source-days" type="number" min={1} max={30} value={days} onChange={(e) => setDays(e.target.value)} />
        </Field>
        {mutation.error && <ErrorBanner message={(mutation.error as Error).message} />}
      </div>
    </Modal>
  );
}

function MessagesModal({ source, onClose }: { source: Source; onClose: () => void }) {
  const query = useQuery({ queryKey: ['source-messages', source.id], queryFn: () => api.sources.messages(source.id, 30), retry: false });
  return (
    <Modal title={`Последние сообщения @${source.username}`} theId="source-messages-modal" onClose={onClose} width="max-w-2xl">
      {query.isLoading && <Skeleton className="h-32" />}
      {query.error && <ErrorBanner message={(query.error as Error).message} onRetry={() => void query.refetch()} />}
      {query.data && query.data.length === 0 && <EmptyState title="Сообщений пока нет" description="Collector ещё не загрузил сообщения из этого источника." />}
      <div className="space-y-2">
        {query.data?.map((message: SourceMessage) => {
          const url = safeExternalUrl(message.message_url);
          return (
            <div key={message.id} className="rounded-md border border-line p-3 text-xs">
              <div className="flex items-center justify-between gap-2 text-muted">
                <span>{formatDate(message.published_at)}</span>
                <div className="flex items-center gap-2">
                  {message.is_processed && <Badge tone="ok">обработано</Badge>}
                  {message.is_matched === false && <Badge>не подошло</Badge>}
                  {url && <a href={url} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">Открыть</a>}
                </div>
              </div>
              <p className="mt-1 whitespace-pre-wrap text-ink">{message.text || '—'}</p>
            </div>
          );
        })}
      </div>
    </Modal>
  );
}

function StatsModal({ source, onClose }: { source: Source; onClose: () => void }) {
  const query = useQuery({ queryKey: ['source-stats', source.id], queryFn: () => api.sources.stats(source.id), retry: false });
  const stats = query.data;
  return (
    <Modal title={`Статистика @${source.username}`} theId="source-stats-modal" onClose={onClose}>
      {query.isLoading && <Skeleton className="h-32" />}
      {query.error && <ErrorBanner message={(query.error as Error).message} onRetry={() => void query.refetch()} />}
      {stats && (
        <dl className="grid grid-cols-2 gap-3 text-sm">
          <Metric label="Статус" value={statusLabel(stats.status)} />
          <Metric label="Вакансий" value={formatNumber(stats.jobs_count)} />
          <Metric label="Обработано" value={formatNumber(stats.messages_processed)} />
          <Metric label="Не обработано" value={formatNumber(stats.messages_unprocessed)} />
          <Metric label="Совпало с правилами" value={formatNumber(stats.messages_matched)} />
          <Metric label="Последнее сообщение" value={formatDate(stats.last_message_at)} />
          <Metric label="Последний импорт" value={formatDate(stats.last_import_at)} />
          <Metric label="Ошибка" value={stats.last_error || '—'} />
        </dl>
      )}
    </Modal>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-md border border-line bg-elevated/40 p-2.5">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-0.5 truncate font-medium text-ink">{value}</dd>
    </div>
  );
}

