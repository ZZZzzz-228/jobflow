import { describe, expect, it } from 'vitest';
import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { KeywordsPage } from '../pages/KeywordsPage';
import { installFetchMock, renderPage } from './helpers';

const groups = [
  {
    id: 1, name: 'Python Development', description: 'Backend', match_mode: 'any', priority: 10, is_active: true,
    case_sensitive: false, whole_word: false, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z',
    keywords: [
      { id: 1, group_id: 1, value: 'Python', kind: 'positive', synonyms: ['питон'], language: null, is_active: true, priority: 100, weight: 1, matches_count: 3, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z' },
      { id: 2, group_id: 1, value: 'Курсы Python', kind: 'negative', synonyms: null, language: 'ru', is_active: true, priority: 100, weight: 1, matches_count: 0, created_at: '2026-12-20T00:00:00Z', updated_at: '2026-12-20T00:00:00Z' },
    ],
  },
];

describe('KeywordsPage', () => {
  it('renders groups, creates a group and adds a keyword', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/api/keyword-groups') && init.method === 'POST') return { status: 201, body: { ...groups[0], id: 2, name: 'Design', keywords: [] } };
      if (url.includes('/api/keywords') && init.method === 'POST') return { status: 201, body: { ...groups[0].keywords[0], id: 3, value: 'FastAPI', group_id: 1 } };
      if (url.includes('/api/keywords')) return { body: groups };
      return { body: {} };
    });

    renderPage(<KeywordsPage />);
    expect((await screen.findAllByText('Python Development')).length).toBeGreaterThan(0);
    expect(screen.getByText('Курсы Python')).toBeInTheDocument();

    await user.click(screen.getByTestId('keyword-group-add'));
    await user.type(screen.getByTestId('keyword-group-name'), 'Design');
    await user.click(screen.getByTestId('keyword-group-submit'));
    await waitFor(() => {
      const call = calls.find((c) => c.method === 'POST' && c.url.endsWith('/api/keyword-groups'));
      expect(call?.body).toMatchObject({ name: 'Design', match_mode: 'any', is_active: true });
    });

    await user.click((await screen.findAllByTestId('keyword-add-in-group'))[0]);
    await user.type(screen.getByTestId('keyword-value'), 'FastAPI');
    await user.type(screen.getByTestId('keyword-synonyms'), 'Django, фастапи');
    await user.click(screen.getByTestId('keyword-submit'));
    await waitFor(() => {
      const call = calls.find((c) => c.method === 'POST' && c.url.endsWith('/api/keywords'));
      expect(call?.body).toMatchObject({ value: 'FastAPI', kind: 'positive', group_id: 1, synonyms: ['Django', 'фастапи'] });
    });
  });

  it('tests keywords against text and shows match details', async () => {
    const user = userEvent.setup();
    const { calls } = installFetchMock((url, init) => {
      if (url.includes('/api/keywords/test') && init.method === 'POST') {
        return { body: { matched: true, excluded: false, matched_terms: ['python'], excluded_terms: [], relevance_score: 0.75, used_fallback_no_rules: false, groups: [{ group_id: 1, group_name: 'Python Development', matched: true, excluded: false, matched_terms: ['python'], excluded_terms: [], score: 0.75 }] } };
      }
      if (url.includes('/api/keywords')) return { body: groups };
      return { body: {} };
    });
    renderPage(<KeywordsPage />);
    await screen.findAllByText('Python Development');
    await user.type(screen.getByTestId('keyword-test'), 'Ищем Python разработчика');
    await user.click(screen.getByTestId('keyword-test-submit'));
    const result = await screen.findByTestId('keyword-test-result');
    expect(result).toHaveTextContent('Подходит');
    expect(result).toHaveTextContent('python');
    expect(result).toHaveTextContent('75%');
    const call = calls.find((c) => c.url.includes('/api/keywords/test'));
    expect(call?.body).toEqual({ text: 'Ищем Python разработчика' });
  });

  it('shows fallback hint when there are no rules', async () => {
    const user = userEvent.setup();
    installFetchMock((url) => {
      if (url.includes('/api/keywords/test')) return { body: { matched: true, excluded: false, matched_terms: [], excluded_terms: [], relevance_score: 0, used_fallback_no_rules: true, groups: [] } };
      return { body: [] };
    });
    renderPage(<KeywordsPage />);
    await screen.findByTestId('keywords-empty');
    await user.type(screen.getByTestId('keyword-test'), 'Любое сообщение');
    await user.click(screen.getByTestId('keyword-test-submit'));
    expect(await screen.findByText(/Нет активных правил/)).toBeInTheDocument();
  });
});

