import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Pencil, Plus, TestTube2, Trash2 } from 'lucide-react';
import { api, type Keyword, type KeywordGroup, type KeywordTest } from '../lib/api';
import {
  Badge,
  Button,
  Card,
  CardHeader,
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
} from '../components/ui';
import { KEYWORD_KIND_LABELS, MATCH_MODE_LABELS } from '../lib/format';

const EMPTY_GROUP = { name: '', description: '', match_mode: 'any' as 'any' | 'all', priority: '100', is_active: true, case_sensitive: false, whole_word: false };
const EMPTY_KEYWORD = { value: '', kind: 'positive' as 'positive' | 'synonym' | 'negative', group_id: '', synonyms: '', language: '', is_active: true, priority: '100', weight: '1' };

type GroupForm = typeof EMPTY_GROUP;
type KeywordForm = typeof EMPTY_KEYWORD;

export function KeywordsPage() {
  const queryClient = useQueryClient();
  const groups = useQuery({ queryKey: ['keywords'], queryFn: () => api.keywords.list(), retry: false });
  const [testText, setTestText] = useState('');
  const [testGroup, setTestGroup] = useState('');
  const [testResult, setTestResult] = useState<KeywordTest | null>(null);
  const [groupForm, setGroupForm] = useState<GroupForm | null>(null);
  const [editGroup, setEditGroup] = useState<KeywordGroup | null>(null);
  const [keywordForm, setKeywordForm] = useState<(KeywordForm & { id?: number }) | null>(null);
  const [deleteKeyword, setDeleteKeyword] = useState<Keyword | null>(null);
  const [deleteGroup, setDeleteGroup] = useState<KeywordGroup | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const allGroups = groups.data ?? [];
  const refresh = () => void queryClient.invalidateQueries({ queryKey: ['keywords'] });

  const createGroup = useMutation({
    mutationFn: (data: GroupForm) => api.groups.create({ name: data.name.trim(), description: data.description.trim() || null, match_mode: data.match_mode, priority: Number(data.priority) || 0, is_active: data.is_active, case_sensitive: data.case_sensitive, whole_word: data.whole_word }),
    onSuccess: (created) => { setGroupForm(null); setNotice(`Группа «${created.name}» создана`); refresh(); },
  });
  const updateGroup = useMutation({
    mutationFn: ({ id, data }: { id: number; data: GroupForm }) => api.groups.update(id, { name: data.name.trim(), description: data.description.trim() || null, match_mode: data.match_mode, priority: Number(data.priority) || 0, is_active: data.is_active, case_sensitive: data.case_sensitive, whole_word: data.whole_word }),
    onSuccess: () => { setEditGroup(null); setNotice('Группа обновлена'); refresh(); },
  });
  const removeGroup = useMutation({
    mutationFn: (id: number) => api.groups.remove(id),
    onSuccess: () => { setDeleteGroup(null); setNotice('Группа удалена'); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const saveKeyword = useMutation({
    mutationFn: (data: KeywordForm & { id?: number }) => {
      const payload = {
        value: data.value.trim(),
        kind: data.kind,
        group_id: data.group_id ? Number(data.group_id) : null,
        synonyms: data.synonyms.split(',').map((s) => s.trim()).filter(Boolean),
        language: data.language || null,
        is_active: data.is_active,
        priority: Number(data.priority) || 0,
        weight: Number(data.weight) || 1,
      };
      return data.id ? api.keywords.update(data.id, payload) : api.keywords.create(payload);
    },
    onSuccess: () => { setKeywordForm(null); setNotice('Ключевое слово сохранено'); refresh(); },
  });
  const removeKeyword = useMutation({
    mutationFn: (id: number) => api.keywords.remove(id),
    onSuccess: () => { setDeleteKeyword(null); refresh(); },
    onError: (e) => setNotice((e as Error).message),
  });
  const runTest = useMutation({
    mutationFn: () => api.keywords.test(testText, testGroup ? Number(testGroup) : undefined),
    onSuccess: (result) => setTestResult(result),
  });

  return (
    <div>
      <PageHeader
        title="Ключевые слова"
        description="Группы правил, синонимы, исключения и проверка соответствия на тексте."
        actions={<Button size="sm" data-testid="keyword-group-add" onClick={() => setGroupForm({ ...EMPTY_GROUP })}><Plus size={14} /> Новая группа</Button>}
      />

      {notice && <div role="status" className="mb-3 rounded-md border border-line bg-elevated px-3 py-2 text-xs text-muted">{notice}</div>}
      {groups.error && <div className="mb-3"><ErrorBanner message={(groups.error as Error).message} onRetry={() => void groups.refetch()} /></div>}

      <div className="grid gap-4 xl:grid-cols-[1fr_380px]">
        <div className="space-y-4">
          {groups.isLoading && <Skeleton className="h-48" />}
          {!groups.isLoading && allGroups.length === 0 && (
            <Card><EmptyState testId="keywords-empty" title="Правил пока нет" description="Создайте группу ключевых слов (например, Python Development) и добавьте положительные и исключающие правила." action={<Button size="sm" onClick={() => setGroupForm({ ...EMPTY_GROUP })}><Plus size={14} /> Создать группу</Button>} /></Card>
          )}
          {allGroups.map((group) => (
            <Card key={group.id} data-testid="keyword-group" className="overflow-hidden">
              <CardHeader
                title={
                  <span className="flex flex-wrap items-center gap-2">
                    {group.name}
                    <Badge tone={group.is_active ? 'accent' : 'neutral'}>{group.is_active ? 'активна' : 'выключена'}</Badge>
                    <Badge>{MATCH_MODE_LABELS[group.match_mode] ?? group.match_mode}</Badge>
                    {group.case_sensitive && <Badge>регистр</Badge>}
                    {group.whole_word && <Badge>слово целиком</Badge>}
                  </span>
                }
                description={group.description || undefined}
                actions={
                  <>
                    <Button variant="secondary" size="sm" data-testid="keyword-add-in-group" onClick={() => setKeywordForm({ ...EMPTY_KEYWORD, group_id: String(group.id) })}><Plus size={13} /> Ключ</Button>
                    <Button variant="ghost" size="sm" data-testid="keyword-group-edit" aria-label="Редактировать группу" onClick={() => setEditGroup(group)}><Pencil size={13} /></Button>
                    <Button variant="ghost" size="sm" data-testid="keyword-group-delete" aria-label="Удалить группу" onClick={() => setDeleteGroup(group)}><Trash2 size={13} /></Button>
                  </>
                }
              />
              <ul className="divide-y divide-line">
                {group.keywords.length === 0 && <li className="px-4 py-3 text-xs text-muted">В группе пока нет ключевых слов.</li>}
                {group.keywords.map((keyword) => (
                  <KeywordRow
                    key={keyword.id}
                    keyword={keyword}
                    onEdit={() => setKeywordForm({ id: keyword.id, value: keyword.value, kind: keyword.kind, group_id: keyword.group_id ? String(keyword.group_id) : '', synonyms: (keyword.synonyms ?? []).join(', '), language: keyword.language ?? '', is_active: keyword.is_active, priority: String(keyword.priority), weight: String(keyword.weight) })}
                    onDelete={() => setDeleteKeyword(keyword)}
                  />
                ))}
              </ul>
            </Card>
          ))}
        </div>

        <div className="space-y-4">
          <Card>
            <CardHeader title="Проверка правил" description="Какой текст пройдёт фильтр ключевых слов" />
            <div className="space-y-3 p-4">
              <Field label="Текст сообщения" htmlFor="keyword-test-text">
                <Textarea id="keyword-test-text" data-testid="keyword-test" rows={6} placeholder="Ищем Python разработчика, FastAPI, удалённо. Курсы Python не нужны." value={testText} onChange={(e) => setTestText(e.target.value)} />
              </Field>
              <Field label="Группа" htmlFor="keyword-test-group">
                <Select id="keyword-test-group" data-testid="keyword-test-group" value={testGroup} onChange={(e) => setTestGroup(e.target.value)}>
                  <option value="">Все активные группы</option>
                  {allGroups.map((group) => <option key={group.id} value={group.id}>{group.name}</option>)}
                </Select>
              </Field>
              <Button data-testid="keyword-test-submit" disabled={!testText.trim() || runTest.isPending} onClick={() => runTest.mutate()}><TestTube2 size={14} /> {runTest.isPending ? 'Проверка…' : 'Проверить'}</Button>
              {runTest.error && <ErrorBanner message={(runTest.error as Error).message} />}
              {testResult && (
                <div data-testid="keyword-test-result" className="space-y-2 rounded-md border border-line bg-elevated/40 p-3 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={Boolean(testResult.matched) && !Boolean(testResult.excluded) ? 'ok' : 'danger'}>
                      {Boolean(testResult.matched) && !Boolean(testResult.excluded) ? 'Подходит' : 'Не подходит'}
                    </Badge>
                    {Boolean(testResult.excluded) && <Badge tone="danger">Есть исключение</Badge>}
                    <span className="text-muted">Релевантность: <b className="tnum text-ink">{Math.round((testResult.relevance_score ?? 0) * 100)}%</b></span>
                  </div>
                  {testResult.used_fallback_no_rules && <div className="text-warn">Нет активных правил. Используем базовые признаки вакансии.</div>}
                  <div><span className="text-faint">Совпавшие слова: </span>{testResult.matched_terms.length ? testResult.matched_terms.join(', ') : '—'}</div>
                  <div><span className="text-faint">Исключения: </span>{testResult.excluded_terms.length ? testResult.excluded_terms.join(', ') : '—'}</div>
                  {testResult.groups.length > 0 && (
                    <ul className="space-y-1 border-t border-line pt-2">
                      {testResult.groups.map((g) => (
                        <li key={g.group_id ?? g.group_name} className="flex flex-wrap items-center justify-between gap-1">
                          <span className="text-ink">{g.group_name}</span>
                          <span className="text-muted">{g.matched && !g.excluded ? 'совпала' : 'нет'} · score {Math.round(g.score * 100)}%</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </div>
          </Card>

          <Card>
            <CardHeader title="Как работают правила" />
            <ul className="list-disc space-y-1.5 px-8 py-3 text-xs text-muted">
              <li>Режим <b className="text-ink">OR</b> — достаточно одного положительного правила; <b className="text-ink">AND</b> — нужно совпадение всех правил группы.</li>
              <li>Исключения отбрасывают сообщение, даже если оно совпало по основным словам.</li>
              <li>Синонимы подключаются к правилу через запятую и учитываются вместе с ним.</li>
              <li>Без активных правил ищем признаки предложения работы. Резюме, рекламу и обсуждения исключаем.</li>
            </ul>
          </Card>
        </div>
      </div>

      {(groupForm || editGroup) && (
        <GroupDialog
          mode={groupForm ? 'create' : 'edit'}
          initial={groupForm ?? { name: editGroup?.name ?? '', description: editGroup?.description ?? '', match_mode: (editGroup?.match_mode as 'any' | 'all') ?? 'any', priority: String(editGroup?.priority ?? 100), is_active: editGroup?.is_active ?? true, case_sensitive: editGroup?.case_sensitive ?? false, whole_word: editGroup?.whole_word ?? false }}
          pending={createGroup.isPending || updateGroup.isPending}
          error={(createGroup.error || updateGroup.error) as Error | null}
          onClose={() => { setGroupForm(null); setEditGroup(null); createGroup.reset(); updateGroup.reset(); }}
          onSubmit={(data) => { createGroup.reset(); updateGroup.reset(); if (editGroup) updateGroup.mutate({ id: editGroup.id, data }); else createGroup.mutate(data); }}
        />
      )}
      {keywordForm && (
        <KeywordDialog
          initial={keywordForm}
          groups={allGroups}
          pending={saveKeyword.isPending}
          error={saveKeyword.error as Error | null}
          onClose={() => { setKeywordForm(null); saveKeyword.reset(); }}
          onSubmit={(data) => saveKeyword.mutate(data)}
        />
      )}
      <ConfirmDialog open={deleteKeyword !== null} title="Удалить ключевое слово?" message={deleteKeyword ? `Правило «${deleteKeyword.value}» будет удалено.` : ''} loading={removeKeyword.isPending} onCancel={() => setDeleteKeyword(null)} onConfirm={() => deleteKeyword && removeKeyword.mutate(deleteKeyword.id)} />
      <ConfirmDialog open={deleteGroup !== null} title="Удалить группу?" message={deleteGroup ? `Группа «${deleteGroup.name}» и все её ключевые слова будут удалены.` : ''} loading={removeGroup.isPending} onCancel={() => setDeleteGroup(null)} onConfirm={() => deleteGroup && removeGroup.mutate(deleteGroup.id)} />
    </div>
  );
}

function KeywordRow({ keyword, onEdit, onDelete }: { keyword: Keyword; onEdit: () => void; onDelete: () => void }) {
  const tone = keyword.kind === 'negative' ? 'danger' : keyword.kind === 'synonym' ? 'accent' : 'ok';
  return (
    <li data-testid="keyword-row" className="flex flex-wrap items-center justify-between gap-2 px-4 py-2">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <Badge tone={tone}>{KEYWORD_KIND_LABELS[keyword.kind] ?? keyword.kind}</Badge>
        <span className="font-medium text-ink">{keyword.value}</span>
        {!keyword.is_active && <Badge>выключено</Badge>}
        {keyword.synonyms && keyword.synonyms.length > 0 && <span className="text-xs text-muted">синонимы: {keyword.synonyms.join(', ')}</span>}
        {keyword.language && <span className="text-[11px] text-faint">язык: {keyword.language}</span>}
        <span className="text-[11px] text-faint">приоритет {keyword.priority} · вес {keyword.weight}</span>
      </div>
      <div className="flex items-center gap-1">
        <Button variant="ghost" size="sm" aria-label="Редактировать ключевое слово" data-testid="keyword-edit" onClick={onEdit}><Pencil size={13} /></Button>
        <Button variant="ghost" size="sm" aria-label="Удалить ключевое слово" data-testid="keyword-delete" onClick={onDelete}><Trash2 size={13} /></Button>
      </div>
    </li>
  );
}

function GroupDialog({ mode, initial, pending, error, onClose, onSubmit }: { mode: 'create' | 'edit'; initial: GroupForm; pending: boolean; error: Error | null; onClose: () => void; onSubmit: (data: GroupForm) => void }) {
  const [form, setForm] = useState<GroupForm>(initial);
  return (
    <Modal title={mode === 'create' ? 'Новая группа ключевых слов' : 'Редактировать группу'} onClose={onClose} width="max-w-lg">
      <form data-testid="keyword-group-form" onSubmit={(e) => { e.preventDefault(); if (form.name.trim()) onSubmit(form); }} className="space-y-3">
        <Field label="Название" htmlFor="kw-group-name"><Input id="kw-group-name" data-testid="keyword-group-name" autoFocus value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Python Development" /></Field>
        <Field label="Описание" htmlFor="kw-group-desc"><Textarea id="kw-group-desc" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Режим соответствия" htmlFor="kw-group-mode">
            <Select id="kw-group-mode" value={form.match_mode} onChange={(e) => setForm({ ...form, match_mode: e.target.value as 'any' | 'all' })}>
              <option value="any">Любое (OR)</option>
              <option value="all">Все (AND)</option>
            </Select>
          </Field>
          <Field label="Приоритет" htmlFor="kw-group-priority"><Input id="kw-group-priority" type="number" min={0} max={10000} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} /></Field>
        </div>
        <div className="flex flex-wrap gap-4">
          <Checkbox label="Активна" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} />
          <Checkbox label="Учитывать регистр" checked={form.case_sensitive} onChange={(e) => setForm({ ...form, case_sensitive: e.target.checked })} />
          <Checkbox label="Только слово целиком" checked={form.whole_word} onChange={(e) => setForm({ ...form, whole_word: e.target.checked })} />
        </div>
        {error && <ErrorBanner message={error.message} />}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" size="sm" onClick={onClose}>Отмена</Button>
          <Button type="submit" size="sm" data-testid="keyword-group-submit" disabled={pending || !form.name.trim()}>{pending ? 'Сохранение…' : 'Сохранить'}</Button>
        </div>
      </form>
    </Modal>
  );
}

function KeywordDialog({ initial, groups, pending, error, onClose, onSubmit }: { initial: KeywordForm & { id?: number }; groups: KeywordGroup[]; pending: boolean; error: Error | null; onClose: () => void; onSubmit: (data: KeywordForm & { id?: number }) => void }) {
  const [form, setForm] = useState(initial);
  return (
    <Modal title={initial.id ? 'Редактировать ключевое слово' : 'Новое ключевое слово'} onClose={onClose} width="max-w-xl">
      <form data-testid="keyword-form" onSubmit={(e) => { e.preventDefault(); if (form.value.trim()) onSubmit(form); }} className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Слово или фраза" htmlFor="kw-value"><Input id="kw-value" data-testid="keyword-value" autoFocus value={form.value} onChange={(e) => setForm({ ...form, value: e.target.value })} placeholder="Python" /></Field>
          <Field label="Тип правила" htmlFor="kw-kind">
            <Select id="kw-kind" data-testid="keyword-kind" value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value as KeywordForm['kind'] })}>
              <option value="positive">Основное (positive)</option>
              <option value="synonym">Синоним (synonym)</option>
              <option value="negative">Исключение (negative)</option>
            </Select>
          </Field>
        </div>
        <Field label="Группа" htmlFor="kw-group">
          <Select id="kw-group" data-testid="keyword-group" value={form.group_id} onChange={(e) => setForm({ ...form, group_id: e.target.value })}>
            <option value="">Без группы</option>
            {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
          </Select>
        </Field>
        <Field label="Синонимы" htmlFor="kw-synonyms" hint="Через запятую: Django, FastAPI, backend">
          <Input id="kw-synonyms" data-testid="keyword-synonyms" value={form.synonyms} onChange={(e) => setForm({ ...form, synonyms: e.target.value })} placeholder="Django, FastAPI, backend" />
        </Field>
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Язык" htmlFor="kw-language">
            <Select id="kw-language" value={form.language} onChange={(e) => setForm({ ...form, language: e.target.value })}>
              <option value="">Любой</option>
              <option value="ru">ru</option>
              <option value="en">en</option>
            </Select>
          </Field>
          <Field label="Приоритет" htmlFor="kw-priority"><Input id="kw-priority" type="number" min={0} value={form.priority} onChange={(e) => setForm({ ...form, priority: e.target.value })} /></Field>
          <Field label="Вес" htmlFor="kw-weight"><Input id="kw-weight" type="number" min={0.1} step={0.1} value={form.weight} onChange={(e) => setForm({ ...form, weight: e.target.value })} /></Field>
          <div className="flex items-end pb-2"><Checkbox label="Активно" checked={form.is_active} onChange={(e) => setForm({ ...form, is_active: e.target.checked })} /></div>
        </div>
        {error && <ErrorBanner message={error.message} />}
        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" size="sm" onClick={onClose}>Отмена</Button>
          <Button type="submit" size="sm" data-testid="keyword-submit" disabled={pending || !form.value.trim()}>{pending ? 'Сохранение…' : 'Сохранить'}</Button>
        </div>
      </form>
    </Modal>
  );
}

