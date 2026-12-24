import { describe, expect, it } from 'vitest';
import {
  candidateStatusLabel,
  formatDate,
  formatDateOnly,
  formatNumber,
  formatPercent,
  formatRelative,
  formatSalary,
  previewTitle,
  professionLabel,
  safeExternalUrl,
  salaryDisplay,
  statusLabel,
  stripMarkdown,
  workFormatLabel,
} from './format';
import { descriptionBlocks } from './jobDescription';

describe('format utilities', () => {
  it('keeps raw salary and falls back to currency', () => {
    expect(formatSalary('$2k', 'USD')).toBe('$2k');
    expect(formatSalary(undefined, 'RUB')).toBe('RUB');
    expect(formatSalary(null, undefined)).toBe('Не указана');
    expect(formatSalary(undefined, 'USD', 1000, 2000)).toContain('1');
  });

  it('formats an ISO date for the requested locale', () => {
    expect(formatDate('2024-01-01T00:00:00Z', 'en-US')).toContain('2024');
    expect(formatDate()).toBe('—');
    expect(formatDate('not-a-date')).toBe('—');
    expect(formatDateOnly('2024-05-10T10:00:00Z', 'ru-RU', 'UTC')).toContain('2024');
  });

  it('formats numbers, percents and relative time', () => {
    expect(formatNumber(1234567, 'en-US')).toBe('1,234,567');
    expect(formatPercent(0.5)).toBe('50%');
    expect(formatRelative('2024-01-01T10:00:00Z', new Date('2024-01-01T10:00:30Z'))).toBe('только что');
    expect(formatRelative('2024-01-01T10:00:00Z', new Date('2024-01-01T10:05:00Z'))).toBe('5 мин назад');
  });

  it('maps labels and validates external URLs', () => {
    expect(professionLabel('developer')).toBe('Разработчик');
    expect(statusLabel('active')).toBe('Активен');
    expect(workFormatLabel('remote')).toBe('Удалённо');
    expect(candidateStatusLabel('verified')).toBe('Проверен');
    expect(safeExternalUrl('https://t.me/pythonjobs')).toBe('https://t.me/pythonjobs');
    expect(safeExternalUrl('javascript:alert(1)')).toBeNull();
  });

  it('splits salary into a clean amount and a separate period', () => {
    expect(salaryDisplay('**Зарплата:** 47 900 руб.', 'RUB', 47900, 47900, null)).toEqual({
      amount: '47\u00A0900\u00A0₽',
      period: 'за месяц',
    });
    expect(salaryDisplay(undefined, 'RUB', 60000, 80000, null).amount).toBe('60\u00A0000 – 80\u00A0000\u00A0₽');
    expect(salaryDisplay(undefined, 'USD', 2500, 2500, 'shift')).toEqual({ amount: '2\u00A0500\u00A0$', period: 'за смену' });
    expect(salaryDisplay(undefined, 'USD', 20, 25, 'hour').period).toBe('в час');
    expect(salaryDisplay('50 000 ₽ за смену')).toEqual({ amount: '50 000 ₽', period: 'за смену' });
    expect(salaryDisplay('$2k', 'USD')).toEqual({ amount: '$2k', period: 'за месяц' });
    expect(salaryDisplay(null, undefined)).toEqual({ amount: null, period: null });
    expect(formatSalary('**Зарплата:** 60 000 руб.')).toBe('60 000 руб.');
  });

  it('strips Telegram markdown from titles, links and service characters', () => {
    expect(stripMarkdown('**Зарплата:** 60 000 руб.')).toBe('Зарплата: 60 000 руб.');
    expect(previewTitle('**Онлайн-репетитор иностранного языка**')).toBe('Онлайн-репетитор иностранного языка');
    expect(previewTitle('[**Планируйте путешествия на 2027**](https://ya.cc/t/abc?erid=123)')).toBe('Планируйте путешествия на 2027');
    expect(previewTitle('[**Учитесь в своём темпе. Высшее с гос. дипломо**](https://ya.cc/t/llik')).toBe('Учитесь в своём темпе. Высшее с гос. дипломо');
    expect(previewTitle('#Менеджер_по_подбору_персонала')).toBe('Менеджер по подбору персонала');
    expect(previewTitle('#ugc #креаторы #вакансия #срочно')).toBe('ugc креаторы вакансия срочно');
    expect(stripMarkdown('Текст **](https://ya.cc/t/abc')).toBe('Текст');
    expect(stripMarkdown('[**Подать заявку**](https://trk.ppdu.ru/click/x?erid=1)')).toBe('Подать заявку');
    expect(stripMarkdown('Опыт _от 3 лет_')).toBe('Опыт от 3 лет');
  });

  it('renders description blocks without markdown or leading hashtags', () => {
    const blocks = descriptionBlocks('#Менеджер_по_подбору_персонала\n\n**Обязанности:**\n• [**Искать** кандидатов](https://t.me/hr/1)\n* Проводить интервью');
    expect(blocks).toEqual([
      { kind: 'heading', text: 'Обязанности' },
      { kind: 'list', text: 'Искать кандидатов\nПроводить интервью' },
    ]);
  });
});

