<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue';
import { useRoute } from 'vue-router';
import { mountRecordDetail } from '../services/record-detail.js';
import { api, download } from '../services/api.js';
import { state, toast } from '../services/state.js';
import { navigate, takeDetailEntry } from '../services/navigation.js';
import { on, esc, date, panel, head, field, formModal, btn } from '../services/forms.js';
const root = ref(),
  route = useRoute(),
  error = ref('');
let controller;
onMounted(async () => {
  controller = mountRecordDetail(root.value, route.params.id, {
    showEntryNotice: takeDetailEntry(route.params.id),
    user: state.user,
    api,
    download,
    on,
    esc,
    date,
    panel,
    head,
    field,
    formModal,
    btn,
    toast,
    navigate,
  });
  try {
    await controller.ready;
    const video = root.value?.querySelector('video'),
      time = Number(route.query.time);
    if (video && route.query.time !== undefined && Number.isFinite(time)) {
      const seek = () => (video.currentTime = Math.min(Math.max(0, time), video.duration || time));
      if (video.readyState) seek();
      else video.addEventListener('loadedmetadata', seek, { once: true });
    }
  } catch (e) {
    error.value = e.message;
  }
});
onBeforeUnmount(() => controller?.dispose());
</script>
<template>
  <div v-if="error" class="view-state state-error" role="alert">
    {{ error }}<button @click="navigate('records')">返回校验记录</button>
  </div>
  <div id="content" ref="root" class="detail-component" />
</template>
