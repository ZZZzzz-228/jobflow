import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Search, SlidersHorizontal, ArrowDown, ArrowUp, X, RefreshCw, Heart, Pencil, MapPin, BriefcaseBusiness, Clock3, MessageCircle, Send, EyeClosed } from 'lucide-react';
import { JobCard, ReplyLink } from './JobCard';
import { getJobReply } from '../lib/jobReply';
import './JobsPage.css';
import { descriptionBlocks, employmentLabels } from '../lib/jobDescription';
import { api, type JobPublication, type Source } from '../lib/api';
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
  Select,
  Skeleton,
  Textarea,
  toneForStatus,
} from '../components/ui';
import { previewTitle, PROFESSION_LABELS, formatDate, formatNumber, professionLabel, safeExternalUrl, salaryDisplay, statusLabel, stripMarkdown, workFormatLabel } from '../lib/format';
import { useAuth } from '../hooks/useAuth';

type Filters = {
  q: string;
  date_from: string;
  date_to: string;
  source_id: string;
  keyword: string;
  salary_min: string;
  salary_max: string;
  currency: string;
  profession: string;
  work_format: string;
  location: string;
  status: string;
  only_new: boolean;
  only_favorites: boolean;
  only_hidden: boolean;
  responses: '' | 'all' | 'opened' | 'applied';
};

const EMPTY_FILTERS: Filters = {
  q: '', date_from: '', date_to: '', source_id: '', keyword: '', salary_min: '', salary_max: '',
  currency: '', profession: '', work_format: '', location: '', status: '', only_new: false, only_favorites: false, only_hidden: false, responses: '',
};

type SortField = 'published_at' | 'salary_axis_usd' | 'title' | 'relevance_score';

const SORT_OPTIONS: Record<SortField, string> = {
  published_at: 'По дате',
  salary_axis_usd: 'По зарплате',
  relevance_score: 'По релевантности',
  title: 'По названию',
};

const JOB_STATUSES = ['new', 'viewed', 'relevant', 'archived', 'rejected'];
const WORK_FORMATS = ['remote', 'office', 'hybrid', 'unknown'];
const CURRENCIES = ['RUB', 'USD', 'EUR', 'KZT', 'BYN', 'UAH'];

function apiFilters(filters: Filters): Record<string, unknown> {
  return {
    q: filters.q.trim() || undefined,
    date_from: filters.date_from || undefined,
    date_to: filters.date_to || undefined,
    source_id: filters.source_id || undefined,
    keyword: filters.keyword.trim() || undefined,
    salary_min: filters.salary_min || undefined,
    salary_max: filters.salary_max || undefined,
    currency: filters.currency || undefined,
    profession: filters.profession || undefined,
    work_format: filters.work_format || undefined,
    location: filters.location.trim() || undefined,
    status: filters.status || undefined,
    only_new: filters.only_new || undefined,
    only_favorites: filters.only_favorites || undefined,
    only_hidden: filters.only_hidden || undefined,
    responses: filters.responses || undefined,
  };
}

export function JobsPage() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const filterToggle = React.useRef<HTMLButtonElement>(null);
  const [expanded, setExpanded] = useState(() => window.matchMedia?.('(min-width: 1024px)').matches ?? false);
  const sortMenu = React.useRef<HTMLDetailsElement>(null);
  React.useEffect(() => {
    const desktop = window.matchMedia?.('(min-width: 1024px)');
    const resize = () => setExpanded(desktop.matches);
    desktop?.addEventListener?.('change', resize);
    return () => desktop?.removeEventListener?.('change', resize);
  }, []);
  const [search, setSearch] = useState('');
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [sort, setSort] = useState<SortField>('published_at');
  const [order, setOrder] = useState<'asc' | 'desc'>('desc');
  const [detailId, setDetailId] = useState<number | null>(() => Number(new URLSearchParams(location.search).get("job")) || null);
  const [lastHidden, setLastHidden] = useState<number | null>(null);
  const undoButton = React.useRef<HTMLButtonElement>(null);
  const hiddenFilter = React.useRef<HTMLButtonElement>(null);
  const params = useMemo(() => ({ ...apiFilters(filters), page, page_size: pageSize, sort, order }), [filters, page, pageSize, sort, order]);
  const jobsQuery = useQuery({
    queryKey: ['jobs', params],
    refetchOnMount: 'always',
    refetchOnWindowFocus: 'always',
    refetchInterval: 30000,
    queryFn: () => api.jobs.list(params),
    retry: false,
  });
  const sourcesQuery = useQuery<{ items: Source[]; total: number }>({
    queryKey: ['sources', 'lookup'],
    queryFn: () => api.sources.list(),
    retry: false,
  });

  const updateFilters = React.useCallback((patch: Partial<Filters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setLastHidden(null);
    setPage(1);
  }, []);

  React.useEffect(() => {
    if (search === filters.q) return;
    const timer = window.setTimeout(() => updateFilters({ q: search }), 300);
    return () => window.clearTimeout(timer);
  }, [search, filters.q, updateFilters]);

  const resetFilters = () => {
    setSearch('');
    updateFilters(EMPTY_FILTERS);
  };

  const toggleSort = (field: SortField) => {
    if (sortMenu.current) {
      sortMenu.current.open = false;
      sortMenu.current.querySelector('summary')?.focus();
    }
    if (sort === field) setOrder(order === 'desc' ? 'asc' : 'desc');
    else {
      setSort(field);
      setOrder(field === 'title' ? 'asc' : 'desc');
    }
    setPage(1);
  };

  const favorites = useMutation({
    mutationFn: ({ id, on }: { id: number; on: boolean }) => api.jobs.favorite(id, on),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['job-detail'] });
    },
  });

  const visibility = useMutation({
    mutationFn: ({ id, hidden }: { id: number; hidden: boolean }) => api.jobs.setHidden(id, hidden),
    onSuccess: async (_, { id, hidden }) => {
      setLastHidden(hidden ? id : null);
      queryClient.removeQueries({ queryKey: ['jobs'], type: 'inactive' });
      await queryClient.invalidateQueries({ queryKey: ['jobs'] });
    },
  });

  React.useEffect(() => {
    if (visibility.isSuccess && document.activeElement === document.body) {
      (undoButton.current ?? hiddenFilter.current)?.focus({ preventScroll: true });
    }
  }, [visibility.isSuccess]);

  const pages = jobsQuery.data?.pages;
  React.useEffect(() => {
    if (pages && page > pages) {
      setPage(pages);
    }
  }, [page, pages]);

  const jobs = jobsQuery.data?.items ?? [];
  const activeFilterCount = Object.entries(filters).filter(([key, value]) =>
    !['q', 'only_new', 'only_favorites', 'only_hidden', 'responses'].includes(key) && String(value).trim()
  ).length;
  const hasFilters = Boolean(activeFilterCount || filters.responses || search || filters.q || filters.only_new || filters.only_favorites || filters.only_hidden);

  return (
    <div className="jobs-page">
      <h2 className="sr-only">Вакансии</h2>
      <form className="jobs-search" role="search" onSubmit={event => {
        event.preventDefault();
        if (search !== filters.q) updateFilters({ q: search });
        else if (page === 1) void jobsQuery.refetch();
        else setPage(1);
      }}>
        <div className="jobs-query">
          <Search aria-hidden="true" />
          <input aria-label="Поиск" id="jobs-q" data-testid="jobs-search" placeholder="Должность или навык"
            value={search} onChange={e => setSearch(e.target.value)} />
          {search && <button type="button" aria-label="Очистить поиск" onClick={() => { setSearch(''); updateFilters({ q: '' }); }}><X /></button>}
        </div>
        <button ref={filterToggle} type="button" className="job-action jobs-filter-toggle" aria-expanded={expanded}
          aria-controls="jobs-filters" onClick={() => setExpanded(!expanded)}>
          Фильтры {activeFilterCount || ''} <SlidersHorizontal aria-hidden="true" />
        </button>
        <button type="submit" className="job-action job-primary">Найти</button>
      </form>

      <div className={expanded ? 'jobs-layout expanded' : 'jobs-layout'}>
      <Card id="jobs-filters" className="jobs-filters" hidden={!expanded}>
        <h3 className="mb-4 flex items-center gap-2 text-lg font-semibold"><SlidersHorizontal /> Фильтры</h3>
        <div className="grid grid-cols-2 gap-x-3 gap-y-4">
          <Field label="Профессия" className="col-span-2" htmlFor="jobs-profession">
            <Select id="jobs-profession" data-testid="jobs-filter-profession" value={filters.profession} onChange={(e) => updateFilters({ profession: e.target.value })}>
              <option value="">Любая</option>
              {Object.keys(PROFESSION_LABELS).map((value) => <option key={value} value={value}>{PROFESSION_LABELS[value]}</option>)}
            </Select>
          </Field>
          <Field label="Формат работы" className="col-span-2" htmlFor="jobs-format">
            <Select id="jobs-format" data-testid="jobs-filter-format" value={filters.work_format} onChange={(e) => updateFilters({ work_format: e.target.value })}>
              <option value="">Любой</option>
              {WORK_FORMATS.map((value) => <option key={value} value={value}>{workFormatLabel(value)}</option>)}
            </Select>
          </Field>
          <Field label="Локация" className="col-span-2" htmlFor="jobs-location">
            <Input id="jobs-location" data-testid="jobs-filter-location" placeholder="Например, Москва" value={filters.location} onChange={(e) => updateFilters({ location: e.target.value })} />
          </Field>
          <Field label="Зарплата от" htmlFor="jobs-salary-min">
            <Input id="jobs-salary-min" data-testid="jobs-filter-salary-min" type="number" min={0} value={filters.salary_min} onChange={(e) => updateFilters({ salary_min: e.target.value })} />
          </Field>
          <Field label="Зарплата до" htmlFor="jobs-salary-max">
            <Input id="jobs-salary-max" data-testid="jobs-filter-salary-max" type="number" min={0} value={filters.salary_max} onChange={(e) => updateFilters({ salary_max: e.target.value })} />
          </Field>
          <Field label="Валюта" className="col-span-2" htmlFor="jobs-currency">
            <Select id="jobs-currency" data-testid="jobs-filter-currency" value={filters.currency} onChange={(e) => updateFilters({ currency: e.target.value })}>
              <option value="">Любая</option>
              {CURRENCIES.map((value) => <option key={value} value={value}>{value}</option>)}
            </Select>
          </Field>
          <Field label="Источник" className="col-span-2" htmlFor="jobs-source">
            <Select id="jobs-source" data-testid="jobs-filter-source" value={filters.source_id} onChange={(e) => updateFilters({ source_id: e.target.value })}>
              <option value="">Все источники</option>
              {sourcesQuery.data?.items.map((source) => (
                <option key={source.id} value={source.id}>@{source.username}</option>
              ))}
            </Select>
          </Field>
          <Field label="Ключевое слово" className="col-span-2" htmlFor="jobs-keyword">
            <Input id="jobs-keyword" data-testid="jobs-filter-keyword" placeholder="python, django…" value={filters.keyword} onChange={(e) => updateFilters({ keyword: e.target.value })} />
          </Field>
          <Field label="Статус" className="col-span-2" htmlFor="jobs-status">
            <Select id="jobs-status" data-testid="jobs-filter-status" value={filters.status} onChange={(e) => updateFilters({ status: e.target.value, only_new: false })}>
              <option value="">Любой статус</option>
              {JOB_STATUSES.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}
            </Select>
          </Field>
          <Field label="Дата с" htmlFor="jobs-from">
            <Input id="jobs-from" data-testid="jobs-filter-date-from" className="!px-1" type="date" value={filters.date_from} onChange={(e) => updateFilters({ date_from: e.target.value })} />
          </Field>
          <Field label="Дата по" htmlFor="jobs-to">
            <Input className="!px-1" id="jobs-to" data-testid="jobs-filter-date-to" type="date" value={filters.date_to} onChange={(e) => updateFilters({ date_to: e.target.value })} />
          </Field>
          <button type="button" className="job-action job-primary col-span-2 lg:!hidden" onClick={() => {
            setExpanded(false);
            filterToggle.current?.focus({ preventScroll: true });
            filterToggle.current?.scrollIntoView({ block: 'start' });
          }}>Показать вакансии</button>
        </div>
      </Card>

      <section className="min-w-0" aria-label="Результаты поиска">
        <div className="jobs-chips" role="group" aria-label="Быстрые фильтры">
          <button aria-pressed={!hasFilters} onClick={resetFilters}>Все вакансии</button>
          <button role="checkbox" aria-checked={filters.only_new} data-testid="jobs-filter-only-new"
            onClick={() => updateFilters({ only_new: !filters.only_new, status: '' })}>Новые</button>
          <button role="checkbox" aria-checked={filters.only_favorites} data-testid="jobs-filter-favorites"
            onClick={() => updateFilters({ only_favorites: !filters.only_favorites })}><Heart /> Избранное</button>
          <button aria-pressed={!!filters.responses} onClick={() => updateFilters({responses: filters.responses ? '' : 'all'})}>Отклики</button>
          <button ref={hiddenFilter} role="checkbox" aria-checked={filters.only_hidden} data-testid="jobs-filter-hidden"
            onClick={() => updateFilters({ only_hidden: !filters.only_hidden })}><EyeClosed /> Скрытые</button>
        </div>

        {!!filters.responses && <div className="response-tabs" role="group" aria-label="История откликов">
          {([['all','Вся история'],['opened','Только переходы'],['applied','Подтверждённые']] as const).map(([key,label]) =>
            <button key={key} aria-pressed={filters.responses === key} onClick={() => updateFilters({responses: key})}>{label}</button>)}
          <p className="w-full text-xs text-muted">После перехода к работодателю отметьте отклик, если отправили его.</p>
        </div>}
        <div className="jobs-toolbar">
          <div className="flex flex-wrap items-center gap-x-4">
            <span aria-live="polite">Найдено <strong className="tnum font-semibold text-ink">{jobsQuery.data ? formatNumber(jobsQuery.data.total) : '…'}</strong></span>
            {hasFilters && <button className="jobs-reset" data-testid="jobs-reset-filters" onClick={resetFilters}>Сбросить всё <X /></button>}
          </div>
          <div className="jobs-options">
            <details className="jobs-sort" ref={sortMenu}
              onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) e.currentTarget.open = false; }}
              onKeyDown={e => {
                if (e.key === 'Escape') {
                  e.currentTarget.open = false;
                  e.currentTarget.querySelector('summary')?.focus();
                }
              }}>
              <summary title="Сортировка вакансий">
                {order === 'desc' ? <ArrowDown /> : <ArrowUp />} {SORT_OPTIONS[sort]}
                <span className="sr-only">{order === 'desc' ? 'по убыванию' : 'по возрастанию'}</span>
              </summary>
              <div role="group" aria-label="Сортировка вакансий">
                {(Object.keys(SORT_OPTIONS) as SortField[]).map(field =>
                  <button key={field} aria-pressed={sort === field} data-testid={'sort-' + field} onClick={() => toggleSort(field)}>
                    {SORT_OPTIONS[field]} {sort === field && (order === 'desc' ? <ArrowDown /> : <ArrowUp />)}
                  </button>)}
              </div>
            </details>
            <Select aria-label="Размер страницы" data-testid="jobs-page-size" value={String(pageSize)}
              onChange={e => { setPageSize(Number(e.target.value)); setPage(1); }}>
              {[10, 20, 50, 100].map(size => <option key={size} value={size}>По {size}</option>)}
            </Select>
            <button type="button" title="Обновить" aria-label="Обновить" data-testid="jobs-refresh"
              onClick={() => void jobsQuery.refetch()}><RefreshCw className={jobsQuery.isFetching ? 'animate-spin' : ''} /></button>
          </div>
        </div>

        <div data-testid="jobs-table" className="space-y-4">
          {lastHidden != null && !filters.only_hidden && (
            <div role="status" className="sticky top-3 z-10 flex flex-wrap items-center gap-2 rounded-2xl border border-line bg-surface px-4 py-2 text-sm shadow-sm">
              Вакансия скрыта
              <button ref={undoButton} className="ml-auto min-h-9 font-semibold text-accent hover:underline" disabled={visibility.isPending}
                onClick={() => visibility.mutate({ id: lastHidden, hidden: false })}>Вернуть</button>
              <button className="-mr-2 p-2 text-muted hover:text-ink" aria-label="Закрыть уведомление" onClick={() => setLastHidden(null)}><X /></button>
            </div>
          )}
          {jobsQuery.error && <ErrorBanner message={jobsQuery.error.message} onRetry={() => void jobsQuery.refetch()} />}
          {favorites.error && <ErrorBanner message={favorites.error.message} />}
          {visibility.error && <ErrorBanner message={visibility.error.message} />}
          {jobsQuery.isLoading && [1,2,3].map(i => <Skeleton key={i} className="h-56 !rounded-3xl" />)}
          {!jobsQuery.isLoading && !jobs.length && !jobsQuery.error && <EmptyState testId="jobs-empty"
            title={filters.only_hidden ? 'Нет скрытых вакансий по этим условиям' : hasFilters ? 'Ничего не найдено' : 'Вакансий пока нет'}
            description={hasFilters ? 'Измените условия поиска.' : !isAdmin ? 'Новые публикации появятся здесь.' : 'Добавьте источник и ключевые слова для сбора вакансий.'}
            action={hasFilters ? <button className="job-action job-primary" onClick={resetFilters}>Сбросить фильтры</button> : undefined} />}
          {jobs.map((job, index) => (
            <JobCard key={job.id} job={job} index={index} hidden={filters.only_hidden}
              saving={favorites.isPending && favorites.variables.id === job.id} updatingVisibility={visibility.isPending}
              onDetails={() => setDetailId(job.id)}
              onFavorite={() => favorites.mutate({ id: job.id, on: !job.is_favorite })}
              onVisibility={() => visibility.mutate({ id: job.id, hidden: !filters.only_hidden })} />
          ))}
        </div>

        {jobsQuery.data && jobsQuery.data.pages > 1 && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 text-sm text-muted">
            <span>Страница {jobsQuery.data.page} из {jobsQuery.data.pages}</span>
            <div className="flex items-center gap-2">
              <Button variant="secondary" size="sm" data-testid="jobs-prev-page" disabled={page <= 1} onClick={() => setPage(page - 1)}>← Назад</Button>
              <Button variant="secondary" size="sm" data-testid="jobs-next-page" disabled={page >= jobsQuery.data.pages} onClick={() => setPage(page + 1)}>Вперёд →</Button>
            </div>
          </div>
        )}
      </section>
      </div>

      {detailId != null && (
        <JobDetailModal
          jobId={detailId}
          isAdmin={isAdmin}
          onClose={() => setDetailId(null)}
          onChanged={() => void queryClient.invalidateQueries({ queryKey: ['jobs'] })}
        />
      )}
    </div>
  );
}

function JobDetailModal({ jobId, isAdmin, onClose, onChanged }: { jobId: number; isAdmin: boolean; onClose: () => void; onChanged: () => void }) {
  const queryClient = useQueryClient();
  const detail = useQuery({ queryKey: ['job-detail', jobId], queryFn: () => api.jobs.get(jobId), retry: false });
  const [status, setStatus] = useState<string>('');
  const [title, setTitle] = useState<string>('');
  const [notes, setNotes] = useState<string>('');
  const [saved, setSaved] = useState(false);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const job = detail.data;

  React.useEffect(() => {
    if (job && !editing) {
      setStatus(job.status);
      setTitle(job.title ?? '');
      setNotes(job.description ?? '');
    }
  }, [job, editing]);

  const save = useMutation({
    mutationFn: () => api.jobs.update(jobId, { status, title: title.trim() || undefined, description: notes === (job?.description ?? '') ? undefined : notes.trim() }),
    onSuccess: () => {
      setSaved(true);
      setEditing(false);
      void queryClient.invalidateQueries({ queryKey: ['job-detail', jobId] });
      onChanged();
    },
  });

  const remove = useMutation({
    mutationFn: () => api.jobs.remove(jobId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['jobs'] });
      onChanged();
      onClose();
    },
  });

  const favorite = useMutation({ mutationFn: () => api.jobs.favorite(jobId, !job?.is_favorite), onSuccess: () => { void queryClient.invalidateQueries({queryKey:['job-detail',jobId]}); onChanged(); } });
  const original = safeExternalUrl(job?.original_url);
  const contact = job?.contact ? stripMarkdown(job.contact).replace(/\s+/g, ' ').trim() : '';
  const telegram = job?.telegram_username?.replace(/^@/, '');
  const blocks = descriptionBlocks(job?.description || job?.original_text);
  const salary = salaryDisplay(job?.salary_raw, job?.salary_currency, job?.salary_min, job?.salary_max, job?.salary_period);
  const rawDistinct = job?.description && job?.original_text && job.original_text.trim() !== job.description?.trim() && !job.publications?.some((p) => p.original_text?.trim() === job.original_text?.trim());
  return (
    <Modal title={editing ? 'Редактирование вакансии' : 'Вакансия'} theId="job-detail-modal" onClose={onClose} width="max-w-4xl" footer={
      <>
        {isAdmin && <Button variant="danger" size="sm" disabled={!job || remove.isPending || save.isPending} onClick={() => setDeleting(true)} data-testid="job-detail-delete">Удалить</Button>}
        {isAdmin && <div className="flex-1" />}
        <Button variant="ghost" size="sm" onClick={() => { if(editing){setEditing(false);setTitle(job?.title ?? '');setStatus(job?.status ?? '');setNotes(job?.description ?? '');}else onClose(); }}>{editing?'Отмена':'Закрыть'}</Button>
        {isAdmin && (editing ? <Button size="sm" disabled={save.isPending || !job} onClick={() => save.mutate()} data-testid="job-detail-save">{save.isPending ? 'Сохранение…' : 'Сохранить'}</Button> : <Button size="sm" disabled={!job} onClick={() => {save.reset();setEditing(true);setSaved(false)}} data-testid="job-detail-edit"><Pencil />Редактировать</Button>)}
      </>
    }>
      {detail.isLoading && <Skeleton className="h-40" />}
      {detail.error && <ErrorBanner message={(detail.error as Error).message} onRetry={() => void detail.refetch()} />}
      {job && (
        <div className="space-y-5">
          {saved && <div role="status" className="rounded-lg bg-ok/10 px-4 py-3 text-sm text-ok">Изменения сохранены</div>}
          {save.error && <ErrorBanner message={(save.error as Error).message} />}
          {favorite.error && <ErrorBanner message={(favorite.error as Error).message} />}
          {!editing && <>
            <div className="enter space-y-4">
              <div className="flex flex-wrap items-center gap-3 text-sm text-muted"><Badge tone={toneForStatus(job.status)}>{statusLabel(job.status)}</Badge><span>{formatDate(job.published_at)}</span><span className="ml-auto text-xs">Соответствие {Math.round(job.relevance_score*100)}%</span></div>
              <h2 className="text-2xl font-bold leading-tight sm:text-3xl">{previewTitle(job.title || job.profession)}</h2>
              <div data-testid="job-detail-salary" className="inline-flex flex-wrap items-baseline gap-x-2 rounded-xl bg-elevated px-4 py-3">
                {salary.amount ? (<>
                  <span className="tnum text-2xl font-bold text-ink">{salary.amount}</span>
                  {salary.period && <span className="text-sm text-muted">{salary.period}</span>}
                </>) : <span className="text-sm text-muted">Зарплата не указана</span>}
              </div>
              <div className="flex flex-wrap gap-2">{job.location && job.location.toLowerCase() !== job.work_format && <Badge><MapPin />{job.location}</Badge>}{job.work_format&&<Badge><BriefcaseBusiness />{workFormatLabel(job.work_format)}</Badge>}{job.experience&&<Badge><Clock3 />{job.experience}</Badge>}{job.employment_type&&<Badge><BriefcaseBusiness />{employmentLabels[job.employment_type] ?? job.employment_type}</Badge>}{job.profession&&<Badge><BriefcaseBusiness />{professionLabel(job.profession)}</Badge>}</div>
              <div className="job-actions">
                <ReplyLink job={job} detail />
                {original && getJobReply(job)?.channel !== 'original' &&
                  <a href={original} rel="noopener noreferrer" target="_blank" className="job-action job-secondary"><Send />Открыть в Telegram</a>}
                <button type="button" className="job-action job-secondary" aria-pressed={job.is_favorite}
                  disabled={favorite.isPending} onClick={() => favorite.mutate()}>
                  <Heart className={job.is_favorite ? 'fill-current text-danger' : ''} />{job.is_favorite ? 'В избранном' : 'В избранное'}
                </button>
              </div>
            </div>
            <div className="grid gap-6 border-t border-line pt-5 md:grid-cols-[minmax(0,1fr)_260px]">
              <div className="min-w-0 space-y-3 text-base leading-7">
                <h3 className="text-xl font-semibold">Описание</h3>
                {blocks.length===0&&<p className="text-muted">Описание не указано</p>}
                {blocks.map((block,index)=>block.kind==='heading'?<h4 className="pt-2 text-lg font-semibold" key={index}>{block.text}</h4>:block.kind==='list'?<ul key={index} className="list-disc space-y-1 pl-5 marker:text-accent">{block.text.split('\n').map((item,i)=><li key={i}>{item}</li>)}</ul>:<p key={index}>{block.text}</p>)}
                {!!job.skills?.length&&<div className="flex flex-wrap gap-2 pt-2">{job.skills.map(skill=><Badge key={skill}>{skill}</Badge>)}</div>}
                {!!job.matched_keywords?.length&&<div className="flex flex-wrap gap-2">{job.matched_keywords.map(word=><Badge key={word} tone="keyword">{word}</Badge>)}</div>}
                {rawDistinct&&journalText(job.original_text)}
              </div>
              <aside className="min-w-0 space-y-4">
                {(contact||telegram)&&<section className="rounded-xl bg-elevated p-4"><h3 className="mb-3 flex items-center gap-2 font-semibold"><MessageCircle />Контакты</h3>{contact && contact !== '@'+telegram && (
                    /^\S+@[^\s@]+\.\S+$/.test(contact)
                      ? <a className="text-accent hover:underline" href={'mailto:'+contact}>{contact}</a>
                      : <CopyContact value={contact} />
                  )}{telegram&&/^[A-Za-z0-9_]{5,32}$/.test(telegram)&&<a className="mt-2 block text-sm font-medium text-accent hover:underline" href={`https://t.me/${telegram}`} target="_blank" rel="noopener noreferrer">@{telegram}</a>}</section>}
                <section><h3 className="mb-3 font-semibold">Публикации ({job.publications?.length ?? 0})</h3><div className="space-y-3">{job.publications?.map(publication=><PublicationRow description={blocks.map(b=>b.text).join(" ")} key={publication.id} publication={publication} />)}</div></section>
              </aside>
            </div>
          </>}
          {editing && isAdmin && <>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Название" htmlFor="detail-title"><Input id="detail-title" data-testid="job-detail-title" value={title} onChange={(e) => setTitle(e.target.value)} /></Field>
            <Field label="Статус" htmlFor="detail-status">
              <Select id="detail-status" data-testid="job-detail-status" value={status} onChange={(e) => setStatus(e.target.value)}>
                {JOB_STATUSES.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}
              </Select>
            </Field>
          </div>
          <Field label="Описание" htmlFor="detail-notes">
            <Textarea id="detail-notes" data-testid="job-detail-description" rows={10} value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Field>
          </>}
          {remove.error && <ErrorBanner message={(remove.error as Error).message} />}
          {isAdmin && <ConfirmDialog open={deleting} title="Удалить вакансию?" message="Вакансия будет перемещена в архив." confirmLabel="Удалить" loading={remove.isPending} onCancel={()=>setDeleting(false)} onConfirm={()=>remove.mutate()} />}
        </div>
      )}
    </Modal>
  );
}

function journalText(text?: string | null) {
  if (!text) return null;
  return (
    <details className="rounded-md border border-line bg-elevated/40 p-3 text-xs text-muted">
      <summary className="cursor-pointer font-medium text-ink">Текст сообщения</summary>
      <pre className="mt-2 whitespace-pre-wrap font-sans">{stripMarkdown(text)}</pre>
    </details>
  );
}

function CopyContact({value}: {value:string}) {
  const [label,setLabel] = useState('Скопировать');
  return <div className="text-sm">{value}
    <button className="block py-1 text-accent hover:underline" onClick={async () => {
      try {
        await navigator.clipboard.writeText(value);
        setLabel('Скопировано');
      } catch { setLabel('Выделите и скопируйте текст вручную'); }
    }}>{label}</button>
  </div>;
}

function PublicationRow({ publication, description }: { publication: JobPublication; description:string }) {
  const [expanded,setExpanded] = useState(false);
  const preview = descriptionBlocks(publication.original_text).map(b=>b.text).join(' ');
  const url = safeExternalUrl(publication.message_url);
  return (
    <div className="rounded-md border border-line bg-elevated/30 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className="font-medium text-ink">
          {publication.source_title || 'Источник'}
          {publication.source_username && <span className="ml-1 font-normal text-muted">@{publication.source_username}</span>}
        </span>
        <div className="flex flex-wrap items-center gap-2 text-muted">
          {publication.is_primary && <Badge tone="accent">Основная</Badge>}
          {publication.published_at && <span>{formatDate(publication.published_at)}</span>}
          {url && <a className="text-accent hover:underline" href={url} target="_blank" rel="noopener noreferrer">Открыть в Telegram</a>}
        </div>
      </div>
      {publication.contact && <div className="mt-2 text-sm text-ink">{publication.contact}</div>}
      {preview && preview !== description && <div className="mt-3 text-sm text-muted">
        <p>{expanded || preview.length <= 110 ? preview : preview.slice(0,110)+'…'}</p>
        {preview.length > 110 && <button className="mt-1 text-accent hover:underline" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>{expanded ? 'Свернуть' : 'Показать полностью'}</button>}
      </div>}
    </div>
  );
}

