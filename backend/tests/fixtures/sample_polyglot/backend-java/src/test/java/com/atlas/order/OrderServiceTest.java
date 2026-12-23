package com.atlas.order;

import org.junit.jupiter.api.Test;

public class OrderServiceTest {
    @Test
    public void testSubmitOrder() {
        InventoryGuard guard = new InventoryGuard();
        OrderServiceImpl service = new OrderServiceImpl(guard);
        service.submitOrder("u100", "2026-12-24");
    }
}
