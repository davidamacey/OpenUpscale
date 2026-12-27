import { expect, it } from 'vitest';
import contract from '../../../backend/openapi.json';
import { MAX_QUERY, readFilters } from './filters';

it('reads only what the list knows', () => {
  const params = new URLSearchParams('q=+first+story+&status=nonsense&kind=film&other=1');
  const known = { q: null, status: ['ready'], kind: ['film'] };
  expect(readFilters(params, known)).toEqual({ q: 'first story', kind: 'film' });
  expect(readFilters(new URLSearchParams(), known)).toEqual({});
});

it('never sends more text than the API takes', () => {
  const { parameters } = contract.paths['/api/media/search'].get;
  const limit = parameters.find((p) => p.name === 'q')?.schema;
  expect(limit).toMatchObject({ maxLength: MAX_QUERY });
});
