<script setup>
defineProps({ title: String });
</script>
<template>
  <div class="page-head">
    <div>
      <h1>{{ title }}</h1>
      <slot name="metadata" />
    </div>
    <div v-if="$slots.actions" class="page-actions"><slot name="actions" /></div>
  </div>
</template>
