<script setup>
defineProps({
  loading: Boolean,
  error: String,
  empty: Boolean,
  emptyText: { type: String, default: '暂无记录' },
});
defineEmits(['retry']);
</script>
<template>
  <div v-if="loading" class="view-state" role="status"><span class="loading-dot" />正在读取…</div>
  <div v-else-if="error" class="view-state state-error" role="alert">
    <span>{{ error }}</span><button type="button" @click="$emit('retry')">重试</button>
  </div>
  <div v-else-if="empty" class="view-state">{{ emptyText }}</div>
  <slot v-else />
</template>
