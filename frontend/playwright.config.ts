import { defineConfig } from "@playwright/test";
import { existsSync } from "node:fs";
import { randomUUID } from "node:crypto";

const baseURL = "http://127.0.0.1:18344";
const api = "http://127.0.0.1:18343";
const venv = process.platform === "win32" ? ".venv\\Scripts\\python.exe" : ".venv/bin/python";
const python = existsSync("../" + venv) ? venv : "python";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  timeout: 90000,
  expect: { timeout: 25000 },
  use: { baseURL, channel: process.env.PW_CHANNEL },
  webServer: [
    {
      cwd: "..",
      command: python + " -m uvicorn server:app --host 127.0.0.1 --port 18343",
      env: {
        FULL_DSN: process.env.XINGFAN_DELIVERY ? process.env.TEST_FULL_DSN! : "",
        PYTHONPATH: "src", ENVIRONMENT: "production", DEMO_MODE_ONLY: "true",
        OPENAI_API_KEY: "", WORKBENCH_MODE: "auto", CORS_ORIGINS: baseURL,
        RATE_LIMIT_RPM: "200",
        DUCKDB_PATH: ":memory:", WORKBENCH_DB: "tmp/e2e-" + randomUUID() + ".sqlite3",
      },
      url: api + "/api/health", timeout: 90000,
    },
    {
      command: "node node_modules/next/dist/bin/next dev --webpack -H 127.0.0.1 -p 18344",
      env: { NEXT_PUBLIC_API_URL: api, NEXT_TELEMETRY_DISABLED: "1" },
      url: baseURL, timeout: 120000,
    },
  ],
});
