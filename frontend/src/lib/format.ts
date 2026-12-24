export type Lang = 'ru' | 'en';

const RU = 'ru-RU';

const CURRENCY_SYMBOLS: Record<string, string> = {
  RUB: '₽', USD: '$', EUR: '€', KZT: '₸', BYN: 'Br', UAH: '₴', GBP: '£', GEL: '₾', AMD: '֏', AZN: '₼',
};

const SALARY_LABEL_RE =
  /^(?:зарплата|заработная\s+плата|з\/п|зп|оклад|оплата(?:\s+труда)?|доход|ставка|salary|pay)\s*[:—–-]\s*/i;

const PERIOD_INLINE_RE = new RegExp(
  [
    String.raw`(?:^|\s)[,;(]?\s*(?:в|\/|за)\s*(?:час|ч\.?|смен[ауы]|смену|день|дн\.?|неделю|месяц|мес\.?|год|проект)(?![а-яёa-z])\s*\)?`,
    String.raw`\s*\/\s*(?:час|ч|hour|день|смену|недел[юи]|мес(?:яц)?|год|week|month|year|project)(?![а-яёa-z])`,
    String.raw`\s*(?:per\s+(?:hour|day|shift|week|month|year|project)|hourly|daily|weekly|monthly|yearly|annually)`,
  ].join('|'),
  'gi',
);

const PERIOD_PATTERNS: [string, RegExp][] = [
  ['hour', /(?:^|[\s(])(?:в|\/|за)\s*час(?![а-яёa-z])|\/\s*ч(?![а-яёa-z])|(?<![а-яёa-z])hourly|per\s+hour/i],
  ['shift', /(?:^|[\s(])(?:в|\/|за)\s*смен[ауы](?![а-яёa-z])|(?<![а-яёa-z])смена\s*оплач|per\s+shift/i],
  ['day', /(?:^|[\s(])(?:в|\/|за)\s*(?:день|дн\.?)(?![а-яёa-z])|(?<![а-яёa-z])daily|per\s+day/i],
  ['week', /(?:^|[\s(])(?:в|\/|за)\s*недел[юи](?![а-яёa-z])|(?<![а-яёa-z])weekly|per\s+week/i],
  ['year', /(?:^|[\s(])(?:в|\/|за)\s*год(?![а-яёa-z])|(?<![а-яёa-z])yearly|per\s+year|annual/i],
  ['month', /(?:^|[\s(])(?:в|\/|за)\s*мес(?:яц|\.)?(?![а-яёa-z])|(?<![а-яёa-z])monthly|per\s+month/i],
  ['project', /(?:^|[\s(])(?:за|\/)\s*проект(?![а-яёa-z])|per\s+project/i],
];

const PERIOD_ALIASES: Record<string, string> = {
  hour: 'hour', hourly: 'hour', час: 'hour',
  day: 'day', daily: 'day', день: 'day',
  shift: 'shift', смена: 'shift', смену: 'shift', 'за смену': 'shift',
  week: 'week', weekly: 'week', неделя: 'week',
  month: 'month', monthly: 'month', месяц: 'month',
  year: 'year', yearly: 'year', annual: 'year', год: 'year',
  project: 'project', проект: 'project',
};

export const SALARY_PERIOD_LABELS: Record<string, string> = {
  hour: 'в час',
  day: 'за день',
  shift: 'за смену',
  week: 'за неделю',
  month: 'за месяц',
  year: 'за год',
  project: 'за проект',
};

export type SalaryDisplay = { amount: string | null; period: string | null };

function normalizePeriod(value?: string | null): string | null {
  if (!value) return null;
  return PERIOD_ALIASES[value.trim().toLowerCase()] ?? null;
}

function detectPeriod(value?: string | null): string | null {
  if (!value) return null;
  for (const [period, pattern] of PERIOD_PATTERNS) {
    if (pattern.test(value)) return period;
  }
  return null;
}

/** Split a salary into a clean amount and a separate payment period label. */
export function salaryDisplay(
  raw?: string | null,
  currency?: string | null,
  min?: number | null,
  max?: number | null,
  period?: string | null,
): SalaryDisplay {
  let amount: string | null = null;
  if (min != null || max != null) {
    const fmt = (n: number) => new Intl.NumberFormat(RU, { maximumFractionDigits: 0 }).format(n);
    const code = currency?.toUpperCase() ?? '';
    const symbol = code ? CURRENCY_SYMBOLS[code] ?? code : '';
    const suffix = symbol ? '\u00A0' + symbol : '';
    if (min != null && max != null && max !== min) amount = `${fmt(min)} – ${fmt(max)}${suffix}`;
    else amount = `${fmt((min ?? max) as number)}${suffix}`;
  } else if (raw && raw.trim()) {
    let text = stripMarkdown(raw).replace(/\s+/g, ' ').trim();
    text = text.replace(/^[•·*—–-]\s*/, '').replace(SALARY_LABEL_RE, '').trim();
    text = text.replace(/^[—–:|\-]\s*/, '').trim();
    text = text.replace(PERIOD_INLINE_RE, ' ').replace(/\s+/g, ' ').trim();
    text = text.replace(/^[,;:—–-]+\s*/, '').replace(/\s*[,;—–-]+$/, '').trim();
    if (text) amount = text;
  }
  if (!amount) return { amount: null, period: null };
  const resolved = normalizePeriod(period) ?? detectPeriod(raw) ?? detectPeriod(amount) ?? 'month';
  return { amount, period: SALARY_PERIOD_LABELS[resolved] ?? SALARY_PERIOD_LABELS.month };
}

export function formatSalary(
  raw?: string | null,
  currency?: string | null,
  min?: number | null,
  max?: number | null,
  period?: string | null,
): string {
  return salaryDisplay(raw, currency, min, max, period).amount ?? (currency || 'Не указана');
}

/**
 * Remove Telegram markdown and service characters from user-visible text:
 * links, bold/italic/code markers, stray asterisks and leading hashtag signs.
 */
export function stripMarkdown(value?: string | null): string {
  if (!value) return '';
  let text = String(value).replace(/\r\n?/g, '\n');
  for (let pass = 0; pass < 4; pass += 1) {
    const next = text.replace(/!?\[([^\[\]]*)\]\(\s*(?:https?:\/\/|www\.|t\.me\/|tg:\/\/)[^)\n]*\)?/gi, '$1');
    if (next === text) break;
    text = next;
  }
  text = text.replace(/\]\(\s*(?:https?:\/\/|www\.|t\.me\/)[^)\n]*\)?/gi, ' ');
  text = text.replace(/\bhttps?:\/\/[^\s)]+/gi, ' ');
  text = text.replace(/\\([_*~`#[\]()])/g, '$1');
  text = text.replace(/\*\*|__|~~|`+/g, '');
  text = text.replace(/(^|[\s(«"'—–-])\*(?=\S)([^*\n]+?)\*(?=$|[\s.,;:!?)»"'])/g, '$1$2');
  text = text.replace(/(^|[\s(«"'—–-])_(?=\S)([^_\n]+?)_(?=$|[\s.,;:!?)»"'])/g, '$1$2');
  text = text.replace(/\*(?=\S)/g, '');
  text = text.replace(/(^|[\s(])#(?=[\p{L}\d])/gu, '$1');
  return text
    .split('\n')
    .map((line) => line.replace(/[ \t]+/g, ' ').replace(/^#{1,6}\s+/, '').trim())
    .join('\n')
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}

export function formatDate(value?: string | null, locale = RU, timeZone?: string): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  try {
    return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeStyle: 'short', timeZone }).format(date);
  } catch {
    return date.toLocaleString();
  }
}

export function formatDateOnly(value?: string | null, locale = RU, timeZone?: string): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  return new Intl.DateTimeFormat(locale, { dateStyle: 'medium', timeZone }).format(date);
}

export function formatNumber(value?: number | null, locale = RU): string {
  if (value == null || Number.isNaN(value)) return '0';
  return new Intl.NumberFormat(locale).format(value);
}

export function formatPercent(value?: number | null): string {
  if (value == null || Number.isNaN(value)) return '0%';
  return `${Math.round(value * 100)}%`;
}

export function formatRelative(value?: string | null, now: Date = new Date()): string {
  if (!value) return '—';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const diffSec = Math.round((now.getTime() - date.getTime()) / 1000);
  if (diffSec < 0) return formatDate(value);
  if (diffSec < 60) return 'только что';
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)} мин назад`;
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)} ч назад`;
  if (diffSec < 7 * 86400) return `${Math.floor(diffSec / 86400)} дн назад`;
  return formatDate(value);
}

export function safeExternalUrl(value?: string | null): string | null {
  if (!value) return null;
  try {
    const url = new URL(value);
    return url.protocol === 'http:' || url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}

export const PROFESSION_LABELS: Record<string, string> = {
  developer: 'Разработчик',
  devops: 'DevOps / инфраструктура',
  qa: 'QA / тестирование',
  designer: 'Дизайнер',
  copywriter: 'Копирайтер / редактор',
  marketing: 'Маркетинг',
  analyst: 'Аналитик',
  support: 'Поддержка',
  manager: 'Менеджер',
  remote: 'Удалённая работа',
  freelance: 'Фриланс',
  internship: 'Стажировка',
};

export function professionLabel(value?: string | null): string {
  if (!value) return '—';
  return PROFESSION_LABELS[value] ?? value;
}

export const WORK_FORMAT_LABELS: Record<string, string> = {
  remote: 'Удалённо',
  office: 'Офис',
  hybrid: 'Гибрид',
  unknown: 'Не указан',
};

export function workFormatLabel(value?: string | null): string {
  if (!value) return '—';
  return WORK_FORMAT_LABELS[value] ?? value;
}

export const EMPLOYMENT_LABELS: Record<string, string> = {
  full_time: 'Полная занятость',
  part_time: 'Частичная занятость',
  contract: 'Контракт',
  freelance: 'Фриланс',
  internship: 'Стажировка',
  unknown: 'Не указана',
};

export const STATUS_LABELS: Record<string, string> = {
  new: 'Новая',
  viewed: 'Просмотрена',
  relevant: 'Актуальна',
  archived: 'В архиве',
  rejected: 'Отклонена',
  pending: 'Ожидает',
  active: 'Активен',
  paused: 'На паузе',
  error: 'Ошибка',
  deleted: 'Удалён',
  stopped: 'Остановлен',
  running: 'Работает',
  starting: 'Запускается',
  stopping: 'Останавливается',
  auth_required: 'Требуется вход',
  reconnecting: 'Переподключение',
  idle: 'Простой',
};

export function statusLabel(value?: string | null): string {
  if (!value) return '—';
  return STATUS_LABELS[value] ?? value;
}

export const CANDIDATE_STATUS_LABELS: Record<string, string> = {
  new: 'Новый',
  verified: 'Проверен',
  unreachable: 'Недоступен',
  added: 'Добавлен',
  rejected: 'Отклонён',
  duplicate: 'Дубликат',
};

export function candidateStatusLabel(value?: string | null): string {
  if (!value) return '—';
  return CANDIDATE_STATUS_LABELS[value] ?? value;
}

export const SOURCE_STATUS_LABELS: Record<string, string> = {
  pending: 'Ожидает',
  active: 'Активен',
  paused: 'На паузе',
  error: 'Ошибка',
  deleted: 'Удалён',
};

export const MATCH_MODE_LABELS: Record<string, string> = { any: 'Любое (OR)', all: 'Все (AND)' };

export const KEYWORD_KIND_LABELS: Record<string, string> = {
  positive: 'Основное',
  synonym: 'Синоним',
  negative: 'Исключение',
};

export function pluralRu(n: number, one: string, few: string, many: string): string {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return one;
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return few;
  return many;
}

export function csvFilename(prefix = 'jobs'): string {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${prefix}-${d.getFullYear()}${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}.csv`;
}

/** Strip Telegram post markup for previews only. */
export function previewTitle(title?: string | null) {
  const cleaned = stripMarkdown(title)
    .replace(/([A-Za-zА-Яа-яЁё0-9])_+(?=[A-Za-zА-Яа-яЁё0-9])/g, '$1 ')
    .replace(/\s*\\+\s*/g, ' / ')
    .replace(/\s+/g, ' ')
    .trim();
  return cleaned || 'Без названия';
}

