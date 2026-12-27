import { expect, it } from 'vitest';
import { MAX_CLIPS, MAX_ENGINES, MAX_SECONDS, MIN_ENGINES, MIN_SECONDS } from '#lib/basket.js';
import contract from '../../../../backend/openapi.json';

it('keeps the forms to the limits of the contract', () => {
  const { RoundRequest, ClipRequest } = contract.components.schemas;
  const { clips, engines } = RoundRequest.properties;
  expect([MAX_CLIPS, MIN_ENGINES, MAX_ENGINES]).toEqual([
    clips.maxItems,
    engines.minItems,
    engines.maxItems,
  ]);
  const { minimum, maximum } = ClipRequest.properties.seconds;
  expect([MIN_SECONDS, MAX_SECONDS]).toEqual([minimum, maximum]);
});
