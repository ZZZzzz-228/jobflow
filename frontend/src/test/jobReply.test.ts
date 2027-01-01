import { describe, expect, it } from 'vitest';
import { getJobReply } from '../lib/jobReply';

const job = {
  contact: null,
  telegram_username: null,
  original_url: 'https://t.me/pythonjobs/42',
  source_usernames: ['pythonjobs'],
};

describe('getJobReply', () => {
  it.each([
    ['@hr_python', 'telegram', 'https://t.me/hr_python'],
    ['t.me/hr_python', 'telegram', 'https://t.me/hr_python'],
    ['https://telegram.me/apply_bot?start=job42', 'telegram', 'https://t.me/apply_bot?start=job42'],
    ['jobs+dev@example.org', 'email', 'mailto:jobs+dev@example.org'],
    ['+7 (900) 123-45-67', 'phone', 'tel:+79001234567'],
    ['8 900 123 45 67', 'phone', 'tel:89001234567'],
    ['https://jobs.example.org/apply?id=42', 'website', 'https://jobs.example.org/apply?id=42'],
  ])('supports %s', (contact, channel, href) => {
    expect(getJobReply({ ...job, contact })).toEqual({ channel, href });
  });

  it('uses the first valid contact in the order returned by the parser', () => {
    expect(getJobReply({ ...job, contact: '@PythonJobs, jobs@example.org, @hr_python', telegram_username: 'PythonJobs' }))
      .toEqual({ channel: 'email', href: 'mailto:jobs@example.org' });
  });

  it('uses the structured Telegram handle when there is no contact', () => {
    expect(getJobReply({ ...job, telegram_username: '@hr_python' }))
      .toEqual({ channel: 'telegram', href: 'https://t.me/hr_python' });
  });

  it('does not address the original channel or pull unrelated handles from text', () => {
    const item = { ...job, source_usernames: [], telegram_username: 'PythonJobs', description: 'Подписывайтесь на @ads_channel' };
    expect(getJobReply(item)).toEqual({ channel: 'original', href: job.original_url });
  });

  it.each([
    'javascript:alert(1)', 'data:text/plain,example', 'https://example.org@other.example/',
    'jobs@example.org?bcc=other@example.org', 't.me/share', 'https://t.me/login/12345',
    '@bad name', 'пишите @somebody', '50000 – 80000', 'https://t.me/pythonjobs/42',
  ])('falls back to the original publication for %s', (contact) => {
    expect(getJobReply({ ...job, contact })).toEqual({ channel: 'original', href: job.original_url });
  });

  it('returns null when neither contact nor original is usable', () => {
    expect(getJobReply({ ...job, original_url: null })).toBeNull();
    expect(getJobReply({ ...job, telegram_username: '@login', original_url: 'javascript:alert(1)' })).toBeNull();
  });
});
