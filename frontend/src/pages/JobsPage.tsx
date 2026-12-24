import React, { useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Search, SlidersHorizontal, ArrowDown, ArrowUp, Download, ExternalLink, Eye, RefreshCw, Heart, Trash2, Pencil, MapPin, BriefcaseBusiness, Clock3, MessageCircle, Send } from 'lucide-react';
import { descriptionBlocks, employmentLabels } from '../lib/jobDescription';
import { api, type JobPublication, type Source } from '../lib/api';
import {
  Badge,
  Button,
  Card,
  Checkbox,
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
import { previewTitle, PROFESSION_LABELS, csvFilename, formatDate, formatNumber, professionLabel, safeExternalUrl, salaryDisplay, statusLabel, stripMarkdown, workFormatLabel } from '../lib/format';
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
};

const EMPTY_FILTERS: Filters = {
  q: '', date_from: '', date_to: '', source_id: '', keyword: '', salary_min: '', salary_max: '',
  currency: '', profession: '', work_format: '', location: '', status: '', only_new: false, only_favorites: false,
};

type SortField = 'published_at' | 'salary_axis_usd' | 'title' | 'relevance_score';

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
  };
}

export function JobsPage() {
  const queryClient = useQueryClient();
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [expanded, setExpanded] = useState(false);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [sort, setSort] = useState<SortField>('published_at');
  const [order, setOrder] = useState<'asc' | 'desc'>('desc');
  const [selected, setSelected] = useState<number[]>([]);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [detailId, setDetailId] = useState<number | null>(() => Number(new URLSearchParams(location.search).get("job")) || null);
  const [notice, setNotice] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const params = useMemo(() => ({ ...apiFilters(filters), page, page_size: pageSize, sort, order }), [filters, page, pageSize, sort, order]);
  const jobsQuery = useQuery({
    queryKey: ['jobs', params],
    queryFn: () => api.jobs.list(params),
    retry: false,
  });
  const sourcesQuery = useQuery<{ items: Source[]; total: number }>({
    queryKey: ['sources', 'lookup'],
    queryFn: () => api.sources.list(),
    retry: false,
  });

  const updateFilters = (patch: Partial<Filters>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setPage(1);
    setSelected([]);
  };

  const toggleSort = (field: SortField) => {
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

  const bulkDelete = useMutation({
    mutationFn: (ids: number[]) => api.jobs.bulkDelete(ids),
    onSuccess: (data) => {
      setConfirmOpen(false);
      setSelected([]);
      setNotice(`Удалено вакансий: ${data.deleted}`);
      void queryClient.invalidateQueries({ queryKey: ['jobs'] });
      void queryClient.invalidateQueries({ queryKey: ['statistics'] });
    },
  });

  const runExport = async () => {
    setExporting(true);
    setNotice(null);
    try {
      const csv = await api.jobs.exportCsv(apiFilters({ ...filters, q: filters.q, status: filters.status }));
      const blob = new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = csvFilename();
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      setExporting(false);
    }
  };

  const jobs = jobsQuery.data?.items ?? [];
  const allSelected = jobs.length > 0 && jobs.every((job) => selected.includes(job.id));
  const activeFilterCount = Object.entries(filters).filter(([, v]) => (typeof v === 'boolean' ? v : String(v).trim() !== '')).length;

  return (
    <div>
      <PageHeader
        title="Вакансии"

        actions={
          <>
            <Button variant="secondary" size="sm" onClick={() => void runExport()} disabled={exporting} data-testid="jobs-export">
              <Download size={14} /> {exporting ? 'Экспорт…' : 'CSV'}
            </Button>
            <Button variant="outline" size="sm" onClick={() => void jobsQuery.refetch()} data-testid="jobs-refresh">
              <RefreshCw size={14} /> Обновить
            </Button>
          </>
        }
      />

      <form className="mb-5 flex gap-2 rounded-xl border border-line bg-surface p-2" onSubmit={event => {
        event.preventDefault();
        if(page === 1) void jobsQuery.refetch();
        else setPage(1);
      }}>
        <label className="flex min-w-0 flex-1 items-center gap-3 pl-3 text-muted">
          <Search />
          <input aria-label="Поиск" id="jobs-q" data-testid="jobs-search" className="h-12 w-full rounded-md bg-transparent px-1 text-lg text-ink placeholder:text-faint" placeholder="Должность, компания или навык" value={filters.q} onChange={e => updateFilters({ q: e.target.value })} />
        </label>
        <Button type="submit" className="!h-12 sm:!px-10">Найти</Button>
      </form>
      <div className="grid items-start gap-5 lg:grid-cols-[340px_minmax(0,1fr)]">
      <Card>
        <button type="button" className="flex w-full items-center gap-2 p-4 font-semibold lg:hidden" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}><SlidersHorizontal /> Все фильтры ({activeFilterCount})</button>
        <h3 className="hidden items-center gap-2 px-4 pt-5 font-semibold lg:flex"><SlidersHorizontal /> Фильтры</h3>
        <div className={`grid-cols-2 gap-3 p-4 lg:grid ${expanded ? 'grid' : 'hidden'} [&>div]:col-span-2 [&>div:nth-child(n+7):nth-child(-n+10)]:col-span-1`}>
          <Field label="Источник" htmlFor="jobs-source">
            <Select id="jobs-source" data-testid="jobs-filter-source" value={filters.source_id} onChange={(e) => updateFilters({ source_id: e.target.value })}>
              <option value="">Все источники</option>
              {sourcesQuery.data?.items.map((source) => (
                <option key={source.id} value={source.id}>@{source.username}</option>
              ))}
            </Select>
          </Field>
          <Field label="Статус" htmlFor="jobs-status">
            <Select id="jobs-status" data-testid="jobs-filter-status" value={filters.status} onChange={(e) => updateFilters({ status: e.target.value })}>
              <option value="">Любой статус</option>
              {JOB_STATUSES.map((value) => <option key={value} value={value}>{statusLabel(value)}</option>)}
            </Select>
          </Field>
          <Field label="Ключевое слово" htmlFor="jobs-keyword">
            <Input id="jobs-keyword" data-testid="jobs-filter-keyword" placeholder="python, django…" value={filters.keyword} onChange={(e) => updateFilters({ keyword: e.target.value })} />
          </Field>
          <Field label="Профессия" htmlFor="jobs-profession">
            <Select id="jobs-profession" data-testid="jobs-filter-profession" value={filters.profession} onChange={(e) => updateFilters({ profession: e.target.value })}>
              <option value="">Любая</option>
              {Object.keys(PROFESSION_LABELS).map((value) => <option key={value} value={value}>{PROFESSION_LABELS[value]}</option>)}
            </Select>
          </Field>
          <Field label="Формат работы" htmlFor="jobs-format">
            <Select id="jobs-format" data-testid="jobs-filter-format" value={filters.work_format} onChange={(e) => updateFilters({ work_format: e.target.value })}>
              <option value="">Любой</option>
              {WORK_FORMATS.map((value) => <option key={value} value={value}>{workFormatLabel(value)}</option>)}
            </Select>
          </Field>
          <Field label="Локация" htmlFor="jobs-location">
            <Input id="jobs-location" data-testid="jobs-filter-location" placeholder="Москва, remote…" value={filters.location} onChange={(e) => updateFilters({ location: e.target.value })} />
          </Field>
          <Field label="Дата с" htmlFor="jobs-from">
            <Input id="jobs-from" data-testid="jobs-filter-date-from" type="date" value={filters.date_from} onChange={(e) => updateFilters({ date_from: e.target.value })} />
          </Field>
          <Field label="Дата по" htmlFor="jobs-to">
            <Input id="jobs-to" data-testid="jobs-filter-date-to" type="date" value={filters.date_to} onChange={(e) => updateFilters({ date_to: e.target.value })} />
          </Field>
          <Field label="Зарплата от" htmlFor="jobs-salary-min">
            <Input id="jobs-salary-min" data-testid="jobs-filter-salary-min" type="number" min={0} value={filters.salary_min} onChange={(e) => updateFilters({ salary_min: e.target.value })} />
          </Field>
          <Field label="Зарплата до" htmlFor="jobs-salary-max">
            <Input id="jobs-salary-max" data-testid="jobs-filter-salary-max" type="number" min={0} value={filters.salary_max} onChange={(e) => updateFilters({ salary_max: e.target.value })} />
          </Field>
          <Field label="Валюта" htmlFor="jobs-currency">
            <Select id="jobs-currency" data-testid="jobs-filter-currency" value={filters.currency} onChange={(e) => updateFilters({ currency: e.target.value })}>
              <option value="">Любая</option>
              {CURRENCIES.map((value) => <option key={value} value={value}>{value}</option>)}
            </Select>
          </Field>
          <div className="flex flex-wrap items-end gap-4 ">
            <Checkbox label="Только новые" data-testid="jobs-filter-only-new" checked={filters.only_new} onChange={(e) => updateFilters({ only_new: e.target.checked })} />
            <Checkbox label="Только избранные" data-testid="jobs-filter-favorites" checked={filters.only_favorites} onChange={(e) => updateFilters({ only_favorites: e.target.checked })} />
          </div>
          <div className="flex items-end justify-end gap-2">
            <Button variant="ghost" size="sm" data-testid="jobs-reset-filters" onClick={() => { setFilters(EMPTY_FILTERS); setPage(1); setSelected([]); }} disabled={activeFilterCount === 0}>
              Сбросить фильтры{activeFilterCount ? ` (${activeFilterCount})` : ''}
            </Button>
          </div>
        </div>
      </Card>

      <section className="min-w-0">
      {notice && (
        <div className="mb-3 rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted" role="status">
          <span>{notice}</span>
        </div>
      )}
      {jobsQuery.error && <div className="mb-3"><ErrorBanner message={(jobsQuery.error as Error).message} onRetry={() => void jobsQuery.refetch()} /></div>}
      {favorites.error && <div className="mb-3"><ErrorBanner message={(favorites.error as Error).message} /></div>}

      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="text-xs text-muted">
            Найдено: <span className="tnum font-medium text-ink">{formatNumber(jobsQuery.data?.total ?? 0)}</span>
            {isAdmin && selected.length > 0 && <> · выбрано <span className="tnum font-medium text-ink">{selected.length}</span></>}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              aria-label="Размер страницы"
              data-testid="jobs-page-size"
              className="!h-9 !w-auto text-xs"
              value={String(pageSize)}
              onChange={(e) => { setPageSize(Number(e.target.value)); setPage(1); setSelected([]); }}
            >
              {[10, 20, 50, 100].map((size) => <option key={size} value={size}>{size} на странице</option>)}
            </Select>
            {isAdmin && (
              <Button variant="danger" size="sm" data-testid="jobs-bulk-delete" disabled={selected.length === 0} onClick={() => setConfirmOpen(true)}>
                <Trash2 size={14} /> Удалить выбранные
              </Button>
            )}
          </div>
        </div>

        <div data-testid="jobs-table" className="space-y-3">
          <div className="mt-3 flex flex-wrap items-center gap-1">
            {isAdmin && (
              <Checkbox aria-label="Выбрать все на странице" label="Все" className="mr-3" data-testid="jobs-select-all" checked={allSelected}
                onChange={e => setSelected(e.target.checked ? jobs.map(job => job.id) : [])} />
            )}
            {([['published_at','Дата'],['title','Название'],['salary_axis_usd','Зарплата'],['relevance_score','Релевантность']] as const).map(([field,label]) =>
              <Button key={field} variant={sort === field ? 'secondary' : 'ghost'} size="sm" data-testid={'sort-'+field} onClick={() => toggleSort(field)}>
                {label} {sort === field && (order === 'desc' ? <ArrowDown /> : <ArrowUp />)}
              </Button>)}
          </div>
          {jobsQuery.isLoading && [1,2,3].map(i => <Skeleton key={i} className="h-52" />)}
          {!jobsQuery.isLoading && !jobs.length && !jobsQuery.error && <EmptyState testId="jobs-empty"
            title={activeFilterCount ? 'Ничего не найдено' : 'Вакансий пока нет'}
            description={activeFilterCount ? 'Измените условия поиска.' : 'Добавьте источник и ключевые слова для сбора вакансий.'}
            action={activeFilterCount ? <Button onClick={() => updateFilters(EMPTY_FILTERS)}>Сбросить фильтры</Button> : undefined} />}
          {jobs.map((job, index) => {
            const original = safeExternalUrl(job.original_url);
            const checked = selected.includes(job.id);
            const salary = salaryDisplay(job.salary_raw, job.salary_currency, job.salary_min, job.salary_max, job.salary_period);
            return <article key={job.id} data-testid="job-row" data-job-id={job.id}
              style={{animationDelay: Math.min(index,5)*24+'ms'}}
              className={`enter lift rounded-xl border bg-surface p-4 sm:p-6 ${checked ? 'border-accent' : 'border-line'}`}>
              <div className="flex items-center gap-3 text-xs text-muted">
                {isAdmin && (
                  <Checkbox aria-label={`Выбрать ${job.title || job.id}`} data-testid="job-select" checked={checked}
                    onChange={e => setSelected(e.target.checked ? [...selected,job.id] : selected.filter(id => id !== job.id))} />
                )}
                <Badge tone={toneForStatus(job.status)}>{statusLabel(job.status)}</Badge>
                <span>{formatDate(job.published_at)}</span>
                <Button className="ml-auto" variant="ghost" aria-label={job.is_favorite ? 'Убрать из избранного' : 'В избранное'} aria-pressed={job.is_favorite} data-testid="job-favorite"
                  onClick={() => favorites.mutate({id:job.id,on:!job.is_favorite})}>
                  <Heart className={job.is_favorite ? 'fill-current text-danger' : ''} />
                </Button>
              </div>
              <button className="mt-2 line-clamp-2 text-left text-2xl font-semibold text-accent hover:underline" onClick={() => setDetailId(job.id)} data-testid="job-title">
                {previewTitle(job.title || job.profession)}
              </button>
              <div data-testid="job-salary" className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                {salary.amount ? (<>
                  <span className="tnum text-xl font-bold text-ink">{salary.amount}</span>
                  {salary.period && <span className="text-sm text-muted">{salary.period}</span>}
                </>) : <span className="text-sm text-muted">Зарплата не указана</span>}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                {job.profession && job.profession !== 'other' && <Badge>{professionLabel(job.profession)}</Badge>}
                {job.work_format && job.work_format !== 'unknown' && <Badge>{workFormatLabel(job.work_format)}</Badge>}
                {job.location && <Badge>{job.location}</Badge>}
                {job.matched_keywords?.slice(0,3).map(kw => <Badge tone="keyword" key={kw}>{kw}</Badge>)}
              </div>
              <footer className="mt-4 flex flex-wrap items-center gap-3 border-t border-line pt-4 text-sm">
                <span className="mr-auto text-muted">{job.source_usernames.map(name => '@'+name).join(', ')}{job.duplicates_count > 0 && ' · +'+job.duplicates_count+' публ.'}</span>
                {original && <a href={original} target="_blank" rel="noopener noreferrer" aria-label="Открыть оригинал в Telegram" data-testid="job-original-link" className="flex items-center gap-2 text-accent hover:underline">Telegram <ExternalLink /></a>}
                <Button variant="secondary" aria-label="Детали" data-testid="job-open-details" onClick={() => setDetailId(job.id)}><Eye /> Подробнее</Button>
              </footer>
            </article>;
          })}
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 text-xs text-muted">
          <span>Страница {jobsQuery.data?.page ?? page} из {jobsQuery.data?.pages ?? 1}</span>
          <div className="flex items-center gap-2">
            <Button variant="secondary" size="sm" data-testid="jobs-prev-page" disabled={page <= 1} onClick={() => setPage((p) => Math.max(1, p - 1))}>← Назад</Button>
            <Button variant="secondary" size="sm" data-testid="jobs-next-page" disabled={!jobsQuery.data || page >= jobsQuery.data.pages} onClick={() => setPage((p) => p + 1)}>Вперёд →</Button>
          </div>
        </div>
      </div>
      </section>
      </div>

      <ConfirmDialog
        open={confirmOpen}
        title="Удалить выбранные вакансии?"
        message={`Количество вакансий для удаления — ${selected.length}. Связанные публикации сохранятся в архиве.`}
        confirmLabel="Удалить"
        loading={bulkDelete.isPending}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={() => bulkDelete.mutate(selected)}
      />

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
              <div className="flex flex-wrap gap-2">{original&&<a href={original} rel="noopener noreferrer" target="_blank" className="inline-flex min-h-11 items-center gap-2 rounded-md bg-accent px-4 font-semibold text-accent-ink hover:opacity-90"><Send />Открыть в Telegram</a>}<Button variant="outline" disabled={favorite.isPending} onClick={() => favorite.mutate()}><Heart className={job.is_favorite ? 'fill-current text-danger' : ''} />{job.is_favorite?'В избранном':'В избранное'}</Button></div>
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
      {preview && preview !== description && <div className="mt-3 text-sm text-muted">
        <p>{expanded || preview.length <= 110 ? preview : preview.slice(0,110)+'…'}</p>
        {preview.length > 110 && <button className="mt-1 text-accent hover:underline" aria-expanded={expanded}
          onClick={() => setExpanded(!expanded)}>{expanded ? 'Свернуть' : 'Показать полностью'}</button>}
      </div>}
    </div>
  );
}

