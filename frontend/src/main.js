import './normalize-location.js';
import {createApp} from 'vue';import App from './App.vue';import router from './router.js';
import '../style.css';import '../workstation.css';import '../detail-reference.css';import '../admin.css';import '../template-editor.css';import './styles/app.css';
const app=createApp(App);app.use(router);app.mount('#app');
