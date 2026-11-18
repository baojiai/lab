import {defineConfig} from 'vite';
import vue from '@vitejs/plugin-vue';
import {copyFileSync,mkdirSync,existsSync} from 'node:fs';
export default defineConfig({
 plugins:[vue(),{name:'print-cards',closeBundle(){mkdirSync('dist',{recursive:true});copyFileSync('cards.html','dist/cards.html');if(existsSync('dist/app.html'))copyFileSync('dist/app.html','dist/index.html')}}],
 build:{outDir:'dist',emptyOutDir:true,rolldownOptions:{input:'app.html'}},
 server:{proxy:{'/api':'http://127.0.0.1:8765'}}
});
