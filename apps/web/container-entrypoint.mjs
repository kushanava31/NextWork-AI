import { readFileSync } from "node:fs";

const origin = new URL(process.env.NEXTMOVE_SITE_URL ?? "http://127.0.0.1:3100");
if (origin.protocol === "https:") {
  process.env.NEXTMOVE_WEB_ENFORCE_SECURE = "true";
} else if (origin.protocol !== "http:" || !["localhost", "127.0.0.1", "[::1]"].includes(origin.hostname)) {
  throw new Error("Configure an HTTPS public origin. Local HTTP is permitted on loopback.");
}

const secret = process.env.NEXTMOVE_WEB_SESSION_KEY_FILE;
if (secret) {
  process.env.NEXTMOVE_WEB_SESSION_KEY = readFileSync(secret, "utf8").trim();
}
if (Buffer.from(process.env.NEXTMOVE_WEB_SESSION_KEY ?? "", "base64").length !== 32) {
  throw new Error("Configure a 32-byte base64 browser session key.");
}
await import("./server.js");
