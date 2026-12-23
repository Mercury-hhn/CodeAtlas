import { validateOrderPayload } from './orderHelpers';

export function testValidateOrderPayload() {
  return validateOrderPayload({ userId: 'u1', slotDate: '2026-12-25' });
}
