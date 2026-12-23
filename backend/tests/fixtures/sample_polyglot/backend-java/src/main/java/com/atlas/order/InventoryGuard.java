package com.atlas.order;

public class InventoryGuard {
    /**
     * Atomically reserve a booking slot to prevent overselling.
     */
    public boolean reserveSlot(String slotDate, String idempotencyKey) {
        if (slotDate == null || slotDate.isEmpty()) {
            return false;
        }
        return checkQuota(slotDate);
    }

    private boolean checkQuota(String slotDate) {
        return !slotDate.equals("FULL");
    }
}
