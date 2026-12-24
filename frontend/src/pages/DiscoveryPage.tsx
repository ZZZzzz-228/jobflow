import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Compass, ExternalLink, Play, Plus, Search, Trash2, X } from 'lucide-react';
import { api, type Candidate, type SearchQuery } from '../lib/api';
import {
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  EmptyState,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Select,
  Skeleton,
  toneForStatus,
} from '../components/ui';
import { candidateStatusLabel, formatDate, formatNumber, safeExternalUrl } from '../lib/format';

export function DiscoveryPage() {
  const queryClient = useQueryClient();
  const [queryText, setQueryText] = useState('');
  const [quickText, setQuickText] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [searchFilter, setSearchFilter] = useState('');
  const [page, setPage] = useState(1);
  const [notice, setNotice] = useState<string | null>(null);
  const [deleteQuery, setDeleteQuery] = useState<SearchQuery | null>(null);

  const queries = useQuery({ queryKey: ['discovery', 'queries'], queryFn: () => api.discovery.queries(), retry: false });
  const listParams = { status: statusFilter || undefined, q: searchFilter.trim() || undefined, page, page_size: 20 };
  const candidates = useQuery({ queryKey: ['discovery', 'list', listParams], queryFn: () => api.discovery.list(listParams), retry: false });

  const refresh = () => {
    setPage(1);
    void queryClient.invalidateQueries({ queryKey: ['discovery'] });
  };

  const createQuery = useMutation({
    mutationFn: () => api.discovery.createQuery({ query: queryText.trim() }),
    onSuccess: (created) => { setQueryText(''); setNotice(`Запрос «${created.query}» добавлен`); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const removeQuery = useMutation({
    mutationFn: (id: number) => api.discovery.deleteQuery(id),
    onSuccess: () => { setDeleteQuery(null); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const toggleQuery = useMutation({
    mutationFn: (item: SearchQuery) => api.discovery.updateQuery(item.id, { is_active: !item.is_active }),
    onSuccess: () => refresh(),
    onError: (e) => setNotice((e as Error).message),
  });
  const runQuery = useMutation({
    mutationFn: (id: number) => api.discovery.runQuery(id),
    onSuccess: (result) => { setNotice(`«${result.query}»: найдено ${result.discovered}, обновлено ${result.updated}${result.status === 'error' && result.error ? ` · ${result.error}` : ''}`); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const quickSearch = useMutation({
    mutationFn: () => api.discovery.search({ query: quickText.trim(), limit: 50 }),
    onSuccess: (result) => { setNotice(`Поиск «${result.query}»: найдено ${result.discovered}, обновлено ${result.updated}${result.error ? ` · ${result.error}` : ''}`); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const approve = useMutation({ mutationFn: (id: number) => api.discovery.approve(id), onSuccess: () => { setNotice('Кандидат добавлен в активные источники'); refresh(); void queryClient.invalidateQueries({ queryKey: ['sources'] }); }, onError: (e) => setNotice((e as Error).message) });
  const reject = useMutation({ mutationFn: (id: number) => api.discovery.reject(id), onSuccess: () => { setNotice('Кандидат отклонён'); refresh(); }, onError: (e) => setNotice((e as Error).message) });
  const verify = useMutation({
    mutationFn: (id: number) => api.discovery.verify(id),
    onSuccess: (result) => { setNotice(`@${result.username}: ${result.detail || candidateStatusLabel(result.status)}`); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });

  const items = candidates.data?.items ?? [];

  return (
    <div>
      <PageHeader title="Найденные сообщества" description="Поиск публичных Telegram-сообществ с вакансиями по каталогам и поисковым системам." />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader title="Поисковые запросы" description="Сохраняйте запросы и запускайте поиск в один клик" />
          <div className="border-b border-line p-4">
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (queryText.trim()) createQuery.mutate(); }}>
              <Field label="Новый запрос" htmlFor="discovery-query" className="min-w-[200px] flex-1">
                <Input id="discovery-query" data-testid="discovery-query-input" placeholder="Работа Python" value={queryText} onChange={(e) => setQueryText(e.target.value)} />
              </Field>
              <Button type="submit" size="sm" data-testid="discovery-query-add" disabled={createQuery.isPending || !queryText.trim()}><Plus size={14} /> Добавить</Button>
            </form>
          </div>
          <div className="divide-y divide-line">
            {queries.isLoading && <div className="p-4"><Skeleton className="h-12" /></div>}
            {queries.error && <div className="p-4"><ErrorBanner message={(queries.error as Error).message} onRetry={() => void queries.refetch()} /></div>}
            {queries.data?.length === 0 && <EmptyState title="Запросов пока нет" description="Добавьте запрос, например «Работа Python» или «Удалённая работа»." />}
            {queries.data?.map((item) => (
              <div key={item.id} data-testid="discovery-query-row" className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                <div className="min-w-0">
                  <div className="flex items-center gap-2 text-sm font-medium text-ink">
                    <span className="truncate">{item.query}</span>
                    {!item.is_active && <Badge>выкл</Badge>}
                  </div>
                  <div className="text-[11px] text-muted">
                    Результатов: {item.results_count} · Последний запуск: {item.last_run_at ? formatDate(item.last_run_at) : '—'}
                    {item.last_error ? ` · ${item.last_error}` : ''}
                  </div>
                </div>
                <div className="flex items-center gap-1">
                  <Button variant="secondary" size="sm" data-testid="discovery-query-run" disabled={runQuery.isPending} onClick={() => runQuery.mutate(item.id)}><Play size={13} /> Запустить</Button>
                  <Button variant="ghost" size="sm" data-testid="discovery-query-toggle" onClick={() => toggleQuery.mutate(item)}>{item.is_active ? 'Пауза' : 'Вкл'}</Button>
                  <Button variant="ghost" size="sm" data-testid="discovery-query-delete" aria-label="Удалить запрос" onClick={() => setDeleteQuery(item)}><Trash2 size={13} /></Button>
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <CardHeader title="Быстрый поиск" description="Разовый поиск без сохранения запроса" />
          <div className="p-4">
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (quickText.trim()) quickSearch.mutate(); }}>
              <Field label="Запрос" htmlFor="discovery-quick" className="min-w-[200px] flex-1">
                <Input id="discovery-quick" data-testid="discovery-search-input" placeholder="Freelance jobs" value={quickText} onChange={(e) => setQuickText(e.target.value)} />
              </Field>
              <Button type="submit" size="sm" data-testid="discovery-search-submit" disabled={quickSearch.isPending || !quickText.trim()}><Search size={14} /> Найти</Button>
            </form>
            <p className="mt-3 text-xs text-muted">Найденные сообщества попадают в список ниже со статусом проверки. Автоматически источники не активируются.</p>
            {quickSearch.data && (
              <div className="mt-3 rounded-md border border-line bg-elevated/40 p-3 text-xs text-muted" data-testid="discovery-search-result">
                Найдено: <b className="text-ink">{quickSearch.data.discovered}</b> · Обновлено: <b className="text-ink">{quickSearch.data.updated}</b> · Статус: {quickSearch.data.status}
                {quickSearch.data.error && <div className="mt-1 text-danger">{quickSearch.data.error}</div>}
              </div>
            )}
          </div>
        </Card>
      </div>

      {notice && <div role="status" data-testid="discovery-notice" className="mt-4 rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted">{notice}</div>}

      <Card className="mt-4">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-line p-4">
          <div className="flex flex-wrap items-end gap-3">
            <Field label="Поиск" htmlFor="discovery-filter-q" className="w-56">
              <Input id="discovery-filter-q" data-testid="discovery-filter-q" value={searchFilter} onChange={(e) => { setSearchFilter(e.target.value); setPage(1); }} placeholder="username, название, тема" />
            </Field>
            <Field label="Статус" htmlFor="discovery-filter-status" className="w-44">
              <Select id="discovery-filter-status" data-testid="discovery-filter-status" value={statusFilter} onChange={(e) => { setStatusFilter(e.target.value); setPage(1); }}>
                <option value="">Все статусы</option>
                {['new', 'verified', 'unreachable', 'added', 'rejected'].map((s) => <option key={s} value={s}>{candidateStatusLabel(s)}</option>)}
              </Select>
            </Field>
          </div>
          <span className="text-xs text-muted">Всего кандидатов: <b className="tnum text-ink">{formatNumber(candidates.data?.total ?? 0)}</b></span>
        </div>
        {candidates.error && <div className="p-4"><ErrorBanner message={(candidates.error as Error).message} onRetry={() => void candidates.refetch()} /></div>}
        <div className="overflow-x-auto">
          <table data-testid="discovery-table" className="w-full min-w-[1020px] text-left text-sm">
            <thead className="border-b border-line bg-elevated/60 text-xs text-muted">
              <tr>
                <th className="px-4 py-2">Сообщество</th>
                <th className="px-2 py-2">Тип</th>
                <th className="px-2 py-2">Тематика</th>
                <th className="px-2 py-2 text-right">Участники</th>
                <th className="px-2 py-2">Происхождение</th>
                <th className="px-2 py-2">Статус</th>
                <th className="px-4 py-2 text-right">Действия</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {candidates.isLoading && [0, 1, 2].map((i) => <tr key={i}><td colSpan={7} className="px-4 py-3"><Skeleton className="h-9" /></td></tr>)}
              {!candidates.isLoading && items.length === 0 && (
                <tr><td colSpan={7}><EmptyState testId="discovery-empty" title="Кандидатов пока нет" description="Запустите поисковый запрос выше, чтобы найти публичные сообщества." /></td></tr>
              )}
              {items.map((item: Candidate) => {
                const link = safeExternalUrl(item.link || `https://t.me/${item.username}`);
                return (
                  <tr key={item.id} data-testid="discovery-row" className="hover:bg-elevated/50">
                    <td className="px-4 py-2">
                      <div className="font-medium text-ink">{item.title || '@' + item.username}</div>
                      <div className="flex items-center gap-1 text-xs text-muted">
                        {link ? <a href={link} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:text-accent">@{item.username}<ExternalLink size={11} /></a> : <span>@{item.username}</span>}
                        {item.matched_query && <span className="text-faint">· «{item.matched_query}»</span>}
                      </div>
                      {item.description && <p className="mt-1 line-clamp-2 max-w-sm text-xs text-muted">{item.description}</p>}
                      {item.validation_error && <div className="mt-1 text-xs text-danger">{item.validation_error}</div>}
                    </td>
                    <td className="px-2 py-2 text-xs text-muted">{item.community_type}</td>
                    <td className="px-2 py-2 text-xs text-muted">{item.inferred_topic || '—'}</td>
                    <td className="tnum px-2 py-2 text-right text-xs">{item.participants_count != null ? formatNumber(item.participants_count) : '—'}</td>
                    <td className="px-2 py-2 text-xs text-muted">{item.origin}</td>
                    <td className="px-2 py-2"><Badge tone={toneForStatus(item.status)}>{candidateStatusLabel(item.status)}</Badge></td>
                    <td className="px-4 py-2">
                      <div className="flex flex-wrap justify-end gap-1">
                        <Button variant="secondary" size="sm" data-testid="discovery-verify" disabled={verify.isPending || item.status === 'added'} onClick={() => verify.mutate(item.id)}><Compass size={13} /> Проверить</Button>
                        <Button variant="ghost" size="sm" data-testid="discovery-approve" title="Добавить в источники" disabled={approve.isPending || item.status === 'added'} onClick={() => approve.mutate(item.id)}><Check size={14} /></Button>
                        <Button variant="ghost" size="sm" data-testid="discovery-reject" title="Отклонить" disabled={reject.isPending || item.status === 'rejected'} onClick={() => reject.mutate(item.id)}><X size={14} /></Button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="flex items-center justify-between border-t border-line px-4 py-3 text-xs text-muted">
          <span>Страница {candidates.data?.page ?? page} из {candidates.data?.pages ?? 1}</span>
          <div className="flex gap-2">
            <Button variant="secondary" size="sm" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>← Назад</Button>
            <Button variant="secondary" size="sm" disabled={!candidates.data || page >= candidates.data.pages} onClick={() => setPage((p) => p + 1)}>Вперёд →</Button>
          </div>
        </div>
      </Card>

      <ConfirmDialog
        open={deleteQuery !== null}
        title="Удалить поисковый запрос?"
        message={deleteQuery ? `Запрос «${deleteQuery.query}» будет удалён.` : ''}
        loading={removeQuery.isPending}
        onCancel={() => setDeleteQuery(null)}
        onConfirm={() => deleteQuery && removeQuery.mutate(deleteQuery.id)}
      />
    </div>
  );
}

