<script setup>
import { ref, reactive, onMounted, onBeforeUnmount } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../services/api.js';
import { state } from '../services/state.js';
const router = useRouter(),
  route = useRoute(),
  form = reactive({ code: '', password: '' }),
  busy = ref(false),
  error = ref(state.bootError),
  mobileUrl = ref(''),
  copyState = ref('idle');
let copyTimer;
onMounted(async () => {
  try {
    const response = await fetch('/api/access-info', { cache: 'no-store' });
    if (response.ok) {
      const info = await response.json();
      mobileUrl.value = typeof info.mobile_url === 'string' ? info.mobile_url : '';
    }
  } catch {
    mobileUrl.value = '';
  }
});
onBeforeUnmount(() => clearTimeout(copyTimer));
async function copyMobile() {
  if (!mobileUrl.value) return;
  let copiedOk = false;
  try {
    await navigator.clipboard.writeText(mobileUrl.value);
    copiedOk = true;
  } catch {
    const area = document.createElement('textarea');
    area.value = mobileUrl.value;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    try {
      copiedOk = document.execCommand('copy');
    } finally {
      area.remove();
    }
  }
  if (!copiedOk) {
    const code = document.querySelector('.login-mobile-access code');
    if (code) {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
    }
  }
  copyState.value = copiedOk ? 'copied' : 'selected';
  clearTimeout(copyTimer);
  copyTimer = setTimeout(() => (copyState.value = 'idle'), 2500);
}
async function login() {
  busy.value = true;
  error.value = '';
  try {
    state.user = await api('/login', 'POST', form);
    state.bootError = '';
    const redirect = route.query.redirect;
    await router.replace(
      typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//')
        ? redirect
        : '/dashboard'
    );
  } catch (e) {
    error.value = e.message;
  } finally {
    busy.value = false;
  }
}
</script>
<template>
  <div class="login">
    <div class="login-form">
      <div class="login-brand">
        <svg viewBox="0 0 32 32" aria-hidden="true">
          <path d="M16 4v23M6 9h20M6 9l-4 10h8L6 9m20 0-4 10h8L26 9M9 28h14" />
        </svg>
        <h1>天平校验系统</h1>
      </div>
      <form id="login" @submit.prevent="login">
        <div class="field">
          <label for="login-code">人员账号</label
          ><input id="login-code" v-model="form.code" autocomplete="username" required />
        </div>
        <div class="field">
          <label for="login-password">登录密码</label
          ><input
            id="login-password"
            v-model="form.password"
            type="password"
            autocomplete="current-password"
            required
          />
        </div>
        <div v-if="error" id="login-error" class="login-error" role="alert">{{ error }}</div>
        <button class="primary" :disabled="busy">{{ busy ? '正在登录…' : '登录' }}</button>
      </form>
      <div v-if="mobileUrl" class="login-mobile-access" aria-live="polite">
        <div class="login-mobile-head">
          <span>手机访问地址</span>
          <button type="button" class="login-mobile-copy" @click="copyMobile">
            {{
              copyState === 'copied' ? '已复制' : copyState === 'selected' ? '已选中，请复制' : '复制'
            }}
          </button>
        </div>
        <code>{{ mobileUrl }}</code>
        <small>手机与电脑连接同一 Wi-Fi 后，在手机浏览器输入此地址</small>
      </div>
      <RouterLink class="register-link" to="/register">注册检验账号</RouterLink>
    </div>
  </div>
</template>
