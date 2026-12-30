import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // 교회 태블릿은 선생님 화면이 들어 있지 않은 별도의 웹앱을 쓴다.
  build: { rollupOptions: { input: { main: "index.html", tablet: "tablet.html" } } },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/maintenance": "http://127.0.0.1:8000" } },
});
