const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict"),
  { pathToFileURL } = require("node:url");
(async () => {
  const browser = await chromium.launch({
    channel: "chrome",
    args: ["--no-proxy-server"],
  });
  try {
    const p = await browser.newPage();
    p.setDefaultTimeout(process.argv[2] ? 45000 : 15000);
    p.on("pageerror", (e) => console.error(e.message));
    p.on("requestfailed", (r) =>
      console.log(r.url().slice(0, 110), r.failure()),
    );
    await p.goto(
      process.argv[2] || pathToFileURL("public-demo/studio.html").href,
      { waitUntil: "domcontentloaded" },
    );
    await p.waitForSelector("#brief");
    for (const width of [1160, 320, 390]) {
      await p.setViewportSize({ width, height: 930 });
      assert.equal(
        await p.evaluate(() => document.documentElement.scrollWidth),
        width,
      );
      if (process.env.CAPTURE)
        await p.screenshot({
          path: "../tour10-" + width + ".png",
          fullPage: true,
        });
      for (const i of [1, 2]) {
        await p.selectOption("#brief", { index: i });
        assert.ok(await p.isHidden("#next"));
      }
      await p.selectOption("#brief", { index: 0 });
      await p.click("#next");
      await p.click("#back");
      await p.click("#next");
      await p.click("#next");
      await p.waitForFunction(
        () => document.querySelector("#clip").currentTime > 0,
      );
      assert.equal(
        await p.evaluate(() => document.querySelector("#clip").duration),
        15,
      );
      await p.click("#next");
      await p.click("#next");
      assert.match(await p.innerText("#title"), /均通过/);
      await p.click("#next");
      console.log(width, "ok");
    }
  } finally {
    await browser.close();
  }
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
