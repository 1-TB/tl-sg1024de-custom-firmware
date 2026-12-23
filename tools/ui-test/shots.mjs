// The pictures in docs/, from an emulator with invented data. usage: SWITCH_URL=http://127.0.0.1:PORT bun shots.mjs
import { key, launch, root } from "./browser.mjs";
const B = process.env.SWITCH_URL; if (!B.includes("127.0.0.1")) throw Error("emulator only");
const b = await launch(), p = await b.newPage({ viewport: { width: 1180, height: 760 }, colorScheme: "light" }); p.setDefaultTimeout(15000);
await p.goto(B + "/"); await p.fill("#key", key); await p.click(".go"); await p.waitForSelector("#app:not([hidden])");
await p.evaluate(async () => { for (const c of ["vlan/mode?on=1", "vlan?id=20&name=Servers&members=00f003&tagged=000003", "vlan?id=30&name=Cameras&members=f00001&tagged=000001", "vlan?id=40&name=Guests&members=000f01&tagged=000001",
  ...[13, 14, 15, 16].map(i => `pvid?port=${i}&id=20`), ...[21, 22, 23, 24].map(i => `pvid?port=${i}&id=30`), ...[9, 10, 11, 12].map(i => `pvid?port=${i}&id=40`), "vlan?id=1&name=Default&members=0f00ff&tagged=000000", "name?name=rack-switch", "save"]) await api(c, "POST"); });
await p.reload(); await p.waitForFunction(() => vlans?.vlans.length === 4 && macs && document.querySelector("#name").textContent === "rack-switch");
// the emulator uses the settings of a real switch: hide its address
const shot = async f => { await p.evaluate(() => { document.querySelector("#about").textContent = `TL-SG1024DE at 192.168.0.1, 02:00:00:00:00:01, build ${sys.build}`; }); await p.screenshot({ path: `${root}/docs/${f}.png`, fullPage: f === "port" }); };
await p.click("#modes [data-m=vlan]"); await p.click("#tabs [data-t=vlans]"); await shot("vlans"); await p.click("#modes [data-m=link]"); await p.click(".jack >> nth=3"); await p.waitForTimeout(26000); await shot("port"); await b.close();
