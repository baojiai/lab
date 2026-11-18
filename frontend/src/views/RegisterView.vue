<script setup>
import { reactive, ref } from 'vue';
import { api } from '../services/api.js';
const form = reactive({ code: '', name: '', password: '', confirm_password: '' }),
  busy = ref(false),
  error = ref(''),
  done = ref(false);
async function register() {
  if (form.password !== form.confirm_password) {
    error.value = '两次输入的密码不一致';
    return;
  }
  busy.value = true;
  error.value = '';
  try {
    await api('/register', 'POST', {
      ...form,
      code: form.code.trim().toUpperCase(),
      name: form.name.trim(),
    });
    done.value = true;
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
      <div class="auth-heading">
        <h1>{{ done ? '注册成功' : '注册检验账号' }}</h1>
        <RouterLink to="/login" aria-label="关闭注册">×</RouterLink>
      </div>
      <div v-if="done">
        <p>{{ form.name }} / {{ form.code.toUpperCase() }}</p>
        <RouterLink to="/login">返回登录</RouterLink>
      </div>
      <form v-else id="register-form" @submit.prevent="register">
        <div class="field">
          <label for="reg-code">人员编号 / 登录账号</label
          ><input
            id="reg-code"
            v-model="form.code"
            pattern="[A-Za-z0-9][A-Za-z0-9_-]{1,29}"
            maxlength="30"
            required
          />
        </div>
        <div class="field">
          <label for="reg-name">姓名</label
          ><input id="reg-name" v-model="form.name" maxlength="40" required />
        </div>
        <div class="field">
          <label for="reg-password">密码</label
          ><input
            id="reg-password"
            v-model="form.password"
            type="password"
            minlength="10"
            maxlength="128"
            required
          />
        </div>
        <div class="field">
          <label for="reg-confirm">确认密码</label
          ><input
            id="reg-confirm"
            v-model="form.confirm_password"
            type="password"
            minlength="10"
            maxlength="128"
            required
          />
        </div>
        <div v-if="error" class="login-error" role="alert">{{ error }}</div>
        <button class="primary" :disabled="busy">{{ busy ? '正在注册…' : '注册检验账号' }}</button>
      </form>
    </div>
  </div>
</template>
