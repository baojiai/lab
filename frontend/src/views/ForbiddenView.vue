<script setup>
import { navigate } from '../services/navigation.js';
</script>
<template>
  <section class="panel view-state" role="alert">
    <h1>当前账号无权访问该页面</h1>
    <button class="primary" @click="navigate('dashboard')">返回工作台</button>
  </section>
</template>
