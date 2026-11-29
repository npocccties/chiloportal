import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// tsconfig.json の baseUrl と同じく、lib/... などをフロントエンドの一番上から読めるようにする
const roots = ["api", "components", "lib", "mocks", "pages", "templates"];

export default defineConfig({
  resolve: {
    alias: Object.fromEntries(
      roots.map((root) => [
        root,
        fileURLToPath(new URL(`./${root}`, import.meta.url)),
      ]),
    ),
  },
});
