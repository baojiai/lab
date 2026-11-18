import { ref, onBeforeUnmount } from 'vue';
export function useTask() {
  const loading = ref(false),
    error = ref('');
  let sequence = 0,
    active = true;
  async function run(callback) {
    const version = ++sequence;
    loading.value = true;
    error.value = '';
    try {
      return await callback(() => active && sequence === version);
    } catch (e) {
      if (active && sequence === version && e.name !== 'AbortError') error.value = e.message;
    } finally {
      if (active && sequence === version) loading.value = false;
    }
  }
  onBeforeUnmount(() => {
    active = false;
    sequence++;
  });
  return { loading, error, run };
}
