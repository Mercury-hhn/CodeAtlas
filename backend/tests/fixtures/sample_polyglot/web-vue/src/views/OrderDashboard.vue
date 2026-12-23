<template>
  <section class="order-dashboard">
    <h1>Order Dashboard</h1>
    <button @click="handleCreateOrder">Submit</button>
    <!-- <script>function fakeCommentedScript() { return 0; }</script> -->
  </section>
</template>

<style scoped>
.order-dashboard { padding: 16px; }
</style>

<script setup lang="ts">
import { submitOrderApi } from '../../../web-ts/src/api/orderApi';
import { validateOrderPayload } from '../../../web-ts/src/utils/orderHelpers';

async function handleCreateOrder(userId: string, slotDate: string) {
  const valid = validateOrderPayload({ userId, slotDate });
  if (!valid) {
    return null;
  }
  return submitOrderApi(userId, slotDate);
}
</script>
