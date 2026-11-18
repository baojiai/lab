<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
import { useRoute } from 'vue-router';
import { templateEditor } from '../../report-templates.js';
import { state, toast } from '../services/state.js';
import { api } from '../services/api.js';
import { navigate } from '../services/navigation.js';
import { head, esc } from '../services/forms.js';
const root = ref(),
  route = useRoute(),
  error = ref('');
let alive = true;
onMounted(async () => {
  try {
    const $ = (selector) =>
      selector === '#content' ? root.value : root.value?.querySelector(selector);
    await templateEditor(route.params.code || undefined, {
      $,
      api,
      head,
      esc,
      navigate,
      back: () => navigate('settings'),
      toast,
      templateScope: state.user.code,
    });
  } catch (e) {
    if (alive) error.value = e.message;
  }
});
onBeforeUnmount(() => {
  alive = false;
  root.value?.dispatchEvent(new Event('template-dispose'));
});
</script>
<template>
  <div v-if="error" class="view-state state-error" role="alert">{{ error }}</div>
  <div ref="root" class="template-editor-component" />
</template>
