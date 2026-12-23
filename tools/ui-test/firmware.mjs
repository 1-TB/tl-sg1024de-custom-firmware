// The firmware buttons of the System tab, on a switch whose new version is on trial and whose spare slot holds an older one. usage: SWITCH_URL=.. bun firmware.mjs [screenshot folder]
import { key, launch } from "./browser.mjs";
const ok = (n, v, i = "") => console.log(v ? "PASS " : "FAIL ", n, v ? "" : i);
const b = await launch(), p = await b.newPage({ viewport: { width: 1180, height: 900 } }); p.setDefaultTimeout(9000); p.on("dialog", x => x.accept());
const text = () => p.textContent("#fwl"), has = (re, t = 9000) => p.waitForFunction(r => new RegExp(r).test(document.querySelector("#fwl").textContent), re, { timeout: t });
await p.goto(process.env.SWITCH_URL + "/#system"); await p.fill("#key", key); await p.click(".go"); await has("On trial"); ok("trial is shown", await p.isVisible("#fkeep") && await p.isVisible("#fback") && !(await p.isVisible("#fcopy")), await text());
if (process.argv[2]) await p.screenshot({ path: process.argv[2] + "/trial.png" });
await p.click("#fkeep"); await has("StateConfirmed"); ok("version kept", !(await p.isVisible("#fkeep")) && await p.isVisible("#fcopy") && await p.isVisible("#fback"), await text());
await p.click("#fcopy"); await has("Same as the running", 50000); ok("copied to the spare slot", !(await p.isVisible("#fcopy")) && !(await p.isVisible("#fback")) && !(await p.textContent("#ferr")), await text() + await p.textContent("#ferr"));
await b.close();
