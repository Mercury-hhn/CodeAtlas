package com.atlas.order;

public interface OrderDao {
    int insertOrder(String userId, String slotDate);
    int countByDate(String slotDate);
}
