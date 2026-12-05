import { defineConfig } from 'vite';

// base './'：产物用相对路径，既能独立静态部署，
// 也能挂在 Streamlit 静态目录 /app/static/sandbox/ 下以 iframe 嵌入。
export default defineConfig({
  base: './',
});