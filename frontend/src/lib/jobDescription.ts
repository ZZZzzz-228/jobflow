import { stripMarkdown } from './format';

export type DescriptionBlock = { kind: 'paragraph' | 'heading' | 'list'; text: string };

export const employmentLabels: Record<string,string> = {
  full_time: 'Полная занятость', part_time: 'Частичная занятость',
  contract: 'По договору', freelance: 'Фриланс', internship: 'Стажировка',
};

/** Turn the raw Telegram text into clean, readable blocks without service markup. */
export function descriptionBlocks(raw?: string | null): DescriptionBlock[] {
  const blocks: DescriptionBlock[] = [];
  for (const line of (raw || '').split('\n')) {
    const source = line.trim();
    if (!source) continue;
    if (!blocks.length && /^(?:#[\p{L}\d_]+\s*)+$/u.test(source.replace(/\*\*|__/g, ''))) continue;
    const value = stripMarkdown(source);
    if (!value) continue;
    const bullet = value.match(/^(?:[•*–—-]|\d+[.)])\s+(.+)/);
    if (bullet) {
      const last = blocks[blocks.length - 1];
      if (last?.kind === 'list') last.text += '\n' + bullet[1];
      else blocks.push({kind:'list', text:bullet[1]});
    } else if (value.endsWith(':') && value.length > 1) {
      blocks.push({kind:'heading', text:value.slice(0,-1).replace(/^#+\s*/, '')});
    } else {
      blocks.push({kind:'paragraph', text:value});
    }
  }
  return blocks;
}
