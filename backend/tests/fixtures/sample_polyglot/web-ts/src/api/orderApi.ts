import { validateOrderPayload } from '../utils/orderHelpers';

export async function submitOrderApi(userId: string, slotDate: string) {
  if (!validateOrderPayload({ userId, slotDate })) {
    throw new Error('Invalid order payload');
  }
  return fetch('/api/orders/submit', {
    method: 'POST',
    body: JSON.stringify({ userId, slotDate }),
  });
}

export const orderApi = {
  fetchRisk(amount: number) {
    return fetch('/api/risk/evaluate', {
      method: 'POST',
      body: JSON.stringify({ amount }),
    });
  },
};
