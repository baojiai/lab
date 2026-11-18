<script setup>
import { ref, reactive } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { api } from '../services/api.js';
import { state } from '../services/state.js';
const router = useRouter(),
  route = useRoute(),
  form = reactive({ code: '', password: '' }),
  busy = ref(false),
  error = ref(state.bootError);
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
      <RouterLink class="register-link" to="/register">注册检验账号</RouterLink>
    </div>
  </div>
</template>
