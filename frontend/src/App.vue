<script setup>
import { onMounted, onBeforeUnmount, watch } from 'vue';
import { useRoute } from 'vue-router';
import AppShell from './components/AppShell.vue';
import { state } from './services/state.js';
import { initializeDialogs } from './services/forms.js';
import { navigate } from './services/navigation.js';
const route = useRoute();
function linkedRecord(event) {
  const link = event.target.closest('[data-record-link]');
  if (link) {
    event.preventDefault();
    navigate('detail', link.dataset.recordLink);
  }
}
watch(
  () => route.fullPath,
  () => document.getElementById('modal')?.close()
);
onMounted(() => {
  initializeDialogs();
  document.addEventListener('click', linkedRecord);
});
onBeforeUnmount(() => document.removeEventListener('click', linkedRecord));
</script>
<template>
  <div v-if="!state.ready" class="view-state boot-state" role="status">正在连接系统…</div>
  <AppShell v-else-if="state.user && !route.meta.public"
    ><RouterView v-slot="{ Component }"
      ><component
        :is="Component"
        :key="route.fullPath + ':' + state.viewRevision" /></RouterView></AppShell
  ><RouterView v-else-if="route.meta.public" />
  <div v-else class="view-state boot-state" role="status">正在切换页面…</div>
  <div id="toast" role="status" :style="{ display: state.message ? 'block' : 'none' }">
    {{ state.message }}
  </div>
  <dialog id="modal" />
</template>
