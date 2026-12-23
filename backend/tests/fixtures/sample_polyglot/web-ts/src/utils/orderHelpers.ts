export interface OrderPayload {
  userId: string;
  slotDate: string;
}

export function validateOrderPayload(payload: OrderPayload): boolean {
  return Boolean(payload.userId && payload.slotDate);
}

export const formatAmount = (amount: number): string => {
  return `CNY ${amount.toFixed(2)}`;
};
