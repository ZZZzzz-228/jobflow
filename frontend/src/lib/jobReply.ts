import type { Job } from './api';
import { safeExternalUrl } from './format';

export type JobReply = {
  href: string;
  channel: 'telegram' | 'email' | 'phone' | 'website' | 'original';
};

type ReplyFields = Pick<Job, 'contact' | 'telegram_username' | 'original_url' | 'source_usernames'>;

const reserved = new Set([
  'joinchat', 'share', 'addstickers', 'addemoji', 'addtheme', 'proxy', 'socks',
  'contact', 'login', 'confirmphone', 'setlanguage', 'invoice', 'boost', 'giftcode',
]);

function externalUrl(value: string | null): URL | null {
  if (!value || !/^https?:\/\//i.test(value) || /[\s\\]/.test(value)) return null;
  const href = safeExternalUrl(value);
  if (!href) return null;
  const url = new URL(href);
  return url.username || url.password ? null : url;
}

function telegramHost(url: URL) {
  return /^(?:www\.)?(?:t\.me|telegram\.me)$/i.test(url.hostname);
}

export function getJobReply(job: ReplyFields): JobReply | null {
  const original = externalUrl(job.original_url);
  const sources = new Set(job.source_usernames.map(name => name.replace(/^@/, '').toLowerCase()));
  if (original && telegramHost(original)) {
    const channel = original.pathname.match(/^\/(?:s\/)?(\w+)\/\d+/i)?.[1];
    if (channel) sources.add(channel.toLowerCase());
  }

  function telegram(handle: string, search = ''): JobReply | null {
    const name = handle.replace(/^@/, '');
    if (!/^[a-z][a-z0-9_]{3,31}$/i.test(name) || reserved.has(name.toLowerCase()) || sources.has(name.toLowerCase())) {
      return null;
    }
    return { channel: 'telegram', href: `https://t.me/${name}${search}` };
  }

  // The parser joins extracted contacts in publication order. Do not scan
  // the description for handles, which can also be credits or channel ads.
  for (const raw of job.contact?.split(/,\s+|;\s*|[\r\n]+/) ?? []) {
    const value = raw.trim();
    if (value.startsWith('@')) {
      const reply = telegram(value);
      if (reply) return reply;
    }
    const email = value.match(/^(?:mailto:)?([\w.+-]+@[\w-]+(?:\.[\w-]+)+)\.?$/i);
    if (email) return { channel: 'email', href: `mailto:${email[1]}` };
    const phone = value.match(/^(?:tel:)?(\+?\d[\d ().-]+\d)$/i);
    if (phone) {
      const number = phone[1].replace(/[ ().-]/g, '');
      if (/^(?:\+\d{10,15}|[78]\d{10})$/.test(number)) return { channel: 'phone', href: `tel:${number}` };
    }

    const link = externalUrl(/^(?:t\.me|telegram\.me)\//i.test(value) ? 'https://' + value : value);
    if (!link || link.href === original?.href) continue;
    if (!telegramHost(link)) return { channel: 'website', href: link.href };
    const name = link.pathname.match(/^\/(\w+)\/?$/)?.[1];
    if (name) {
      const reply = telegram(name, link.search);
      if (reply) return reply;
    }
  }

  return telegram(job.telegram_username?.trim() ?? '')
    ?? (original ? { channel: 'original', href: original.href } : null);
}
