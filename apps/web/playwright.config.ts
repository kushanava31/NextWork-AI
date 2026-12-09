import { defineConfig,devices } from "@playwright/test";

export default defineConfig({
  testDir:"./tests",
  testMatch:"**/*.spec.ts",
  use:{baseURL:process.env.NEXTMOVE_TEST_WEB_URL??"http://127.0.0.1:3000",...devices["Desktop Chrome"],
       ...(process.env.NEXTMOVE_PLAYWRIGHT_EXECUTABLE?{launchOptions:{executablePath:process.env.NEXTMOVE_PLAYWRIGHT_EXECUTABLE}}:{})},
  workers:1,
  retries:0,
  reporter:"list",
});
