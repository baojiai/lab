<script setup>
defineProps({ title: String });
</script>
<template>
  <section class="panel">
    <div v-if="title || $slots.actions" class="panel-head">
      <h2>{{ title }}</h2>
      <slot name="actions" />
    </div>
    <slot />
  </section>
</template>
