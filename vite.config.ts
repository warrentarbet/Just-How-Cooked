import { defineConfig } from "vite";
import solid from "vite-plugin-solid";

export default defineConfig(({ isSsrBuild }) => ({
  plugins: [solid({ ssr: true })],
  build: isSsrBuild
    ? { target: "node20", emptyOutDir: true, copyPublicDir: false, minify: false, reportCompressedSize: false, rollupOptions: { output: { inlineDynamicImports: true } } }
    : { target: "es2022", outDir: "dist/client", emptyOutDir: true, manifest: true },
  ssr: { noExternal: true },
}));
