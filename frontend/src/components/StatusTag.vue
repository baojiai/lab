<script setup>
import { computed } from 'vue';
import { statuses } from '../services/state.js';
const props = defineProps({ value: String });
const tone = computed(() =>
  ['pending', 'confirming', 'returned', 'analyzing'].includes(props.value)
    ? 'amber'
    : ['过程无效', '天平异常', '身份不一致', 'failed'].includes(props.value)
      ? 'red'
      : ['reviewed', '校验有效', '启用'].includes(props.value)
        ? 'green'
        : 'gray'
);
</script>
<template>
  <span class="tag" :class="tone">{{ statuses[value] || value || '—' }}</span>
</template>
