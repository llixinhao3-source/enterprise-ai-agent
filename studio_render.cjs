// A fixed local renderer. No user-provided URLs or workflow code.
const { chromium } = require("playwright-core");
const { pathToFileURL } = require("node:url");
const path = require("node:path");
const fs = require("node:fs");
(async () => {
  const [source, target, template] = process.argv.slice(2);
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    await page.route(/^https?:/, route => route.abort());
    await page.goto(pathToFileURL(path.resolve(__dirname, "../ai-video-studio/index.html")).href);
    await page.selectOption("#scene", template);
    await page.setInputFiles("#pic", source);
    await page.waitForFunction(() => product !== null);
    await page.fill("#copy", fs.readFileSync(0, "utf8"));
    await page.click("#render");
    await page.waitForSelector("#save:visible");
    const ready = page.waitForEvent("download");
    await page.click("#save");
    await (await ready).saveAs(target);
  } finally {
    await browser.close();
  }
})().catch(() => { process.exitCode = 1; });
