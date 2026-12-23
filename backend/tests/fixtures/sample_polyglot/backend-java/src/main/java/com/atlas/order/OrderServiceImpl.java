package com.atlas.order;

import org.springframework.stereotype.Service;

@Service
public class OrderServiceImpl implements OrderService {
    private final InventoryGuard inventoryGuard;
    private final OrderDao orderDao;

    public OrderServiceImpl(InventoryGuard inventoryGuard, OrderDao orderDao) {
        this.inventoryGuard = inventoryGuard;
        this.orderDao = orderDao;
    }

    @Override
    public String submitOrder(String userId, String slotDate) {
        boolean reserved = inventoryGuard.reserveSlot(slotDate, userId + ":" + slotDate);
        if (!reserved) {
            throw new IllegalStateException("Slot exhausted");
        }
        orderDao.insertOrder(userId, slotDate);
        return "ORDER-" + userId;
    }

    public String submitOrder(String userId) {
        return submitOrder(userId, "DEFAULT");
    }
}
