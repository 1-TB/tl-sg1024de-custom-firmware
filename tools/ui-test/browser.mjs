// The project folder, the API key and a headless Chromium: CHROMIUM=/path/to/chrome, or the newest one from "bunx playwright-core install chromium-headless-shell"
import { chromium } from "playwright-core"; import { existsSync, readFileSync, readdirSync } from "fs"; import { homedir } from "os"; import { resolve } from "path";
export const root = resolve(import.meta.dirname, "../.."), key = readFileSync(root + "/api.key", "utf8").trim();
function find() { const base = homedir() + "/.cache/ms-playwright/", d = (existsSync(base) ? readdirSync(base) : []).filter(x => x.startsWith("chromium_headless_shell-")).sort((a, b) => b.split("-")[1] - a.split("-")[1])[0];
  if (!d) throw Error("no Chromium: set CHROMIUM or run bunx playwright-core install chromium-headless-shell"); const s = readdirSync(base + d).find(x => x.startsWith("chrome")); return `${base}${d}/${s}/` + readdirSync(`${base}${d}/${s}`).find(x => /^(chrome-)?headless.shell$/.test(x)); }
export const launch = () => chromium.launch({ executablePath: process.env.CHROMIUM || find() });
