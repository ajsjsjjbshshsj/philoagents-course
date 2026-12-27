import { defineConfig } from "vite";
import { readdirSync, copyFileSync, mkdirSync, existsSync } from "node:fs";
import { fileURLToPath } from "node:url";
const portraits = fileURLToPath(
  new URL("../../philoagents-ui/public/assets/portraits/", import.meta.url),
);
export default defineConfig({
  plugins: [
    {
      name: "portrait-assets",
      closeBundle() {
        mkdirSync("dist/avatars", { recursive: true });
        for (const id of readdirSync(portraits))
          for (const ext of ["jpg", "png"]) {
            const source = portraits + id + "/" + id + "-calm." + ext;
            if (existsSync(source))
              copyFileSync(source, "dist/avatars/" + id + "." + ext);
          }
      },
    },
  ],
});
