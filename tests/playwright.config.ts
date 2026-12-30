// Runs browser specs against a disposable preview server and collects artifacts under .relay/tests.

import { mkdirSync } from "node:fs";
import { resolve } from "node:path";
import { defineConfig } from "@playwright/test";

const root = resolve(__dirname, "..");
const artifacts = resolve(root, ".relay/tests");
mkdirSync(artifacts, { recursive: true });

export default defineConfig({
  outputDir: resolve(artifacts, "playwright"),
  testDir: "./e2e",
  workers: 1,
  timeout: 45000,
  use: {
    channel: process.env.RELAY_BROWSER_CHANNEL,
    baseURL: "http://127.0.0.1:8024",
    trace: "retain-on-failure",
  },
  webServer: {
    cwd: root,
    command: "python app.py --mode preview --port 8024",
    env: { RELAY_DB: resolve(artifacts, `e2e-${Date.now()}.sqlite3`) },
    url: "http://127.0.0.1:8024/api/info",
    reuseExistingServer: false,
  },
});
