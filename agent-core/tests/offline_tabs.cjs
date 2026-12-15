// Optional smoke check. Pass a generated study.html with a drill in slot 0.
// Playwright and Chrome are only needed for this development check.
const {chromium} = require("playwright-core");
const {pathToFileURL} = require("node:url");
const assert = require("node:assert/strict");

async function check(browser, locks) {
  const context = await browser.newContext({offline: true});
  try {
    if (!locks) {
      await context.addInitScript(() => Object.defineProperty(navigator, "locks", {value: undefined}));
    }
    const url = pathToFileURL(process.argv[2]).href;
    const a = await context.newPage(), b = await context.newPage();
    for (const page of [a, b]) {
      page.setDefaultTimeout(3000);
      await page.goto(url);
    }
    await a.click('[data-tab="drill"]');
    await a.fill("#ans-0", "重要记录");
    if (locks) {
      await b.waitForSelector("#busy");
      assert.equal(await b.isVisible("#workbench"), false);
    } else {
      await b.click('[data-tab="cards"]');
      assert.match(await b.innerText("#storage"), /停止保存/);
    }
    await a.close();
    if (!locks) await b.reload();
    assert.equal(await b.inputValue("#ans-0"), "重要记录");
    await b.fill("#ans-0", "继续作答");
    await b.reload();
    assert.equal(await b.inputValue("#ans-0"), "继续作答");
    if (locks) {
      const broken = JSON.stringify({answers: ["珍贵的旧答案"], tab: "unknown"});
      await b.evaluate(raw => localStorage.setItem(storageKey, raw), broken);
      await b.reload();
      await b.click('[data-tab="drill"]');
      await b.fill("#ans-0", "新答案");
      assert.match(await b.innerText("#storage"), /保留原记录/);
      assert.equal(await b.evaluate(() => localStorage.getItem(storageKey)), broken);
      const saved = b.waitForEvent("download");
      await b.click("#storage button");
      const backup = await saved;
      assert.equal(require("node:fs").readFileSync(await backup.path(), "utf8"), broken);
      console.log("Unrecognized snapshot retained and downloaded OK");
    }
    console.log(locks ? "Web Locks handoff OK" : "Fallback stale write blocked OK");
  } finally {
    await context.close();
  }
}

(async () => {
  const browser = await chromium.launch({channel: "chrome", headless: true});
  try {
    console.log("Chrome", browser.version());
    await check(browser, true);
    await check(browser, false);
  } finally {
    await browser.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
