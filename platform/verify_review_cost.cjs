const { chromium } = require("playwright-core"),
  assert = require("node:assert/strict"),
  path = require("node:path"),
  { pathToFileURL } = require("node:url");
(async () => {
  const b = await chromium.launch({
    channel: "chrome",
    args: ["--no-sandbox"],
  });
  try {
    const p = await b.newPage();
    const errors = [];
    p.on("pageerror", (e) => errors.push(e.message));
    p.setDefaultTimeout(6000);
    await p.context().setOffline(true);
    await p.goto(
      pathToFileURL(path.resolve("public-demo/review-cost.html")).href,
    );
    const cost = (key) => p.locator('[data-key="' + key + '"] b').innerText();
    for (const width of [320, 390, 1160]) {
      await p.setViewportSize({ width, height: 1080 });
      assert.equal(
        await p.evaluate(() => document.documentElement.scrollWidth),
        width,
      );
      assert.equal(await cost("base"), "¥690.00");
      assert.equal(await cost("bound"), "¥596.00");
      assert.equal(await cost("tuned"), "¥752.00");
      if (process.argv[2])
        await p.screenshot({ path: process.argv[2] + width + ".png" });
    }
    await p.click('[data-key="v21"]');
    await p.selectOption("#filter", { index: 3 });
    assert.equal(await p.locator("article").count(), 11);
    const lost = p.locator("input").nth(2);
    await lost.fill("0");
    assert.equal(await cost("base"), "¥190.00");
    await lost.fill("-1");
    assert.equal(await cost("base"), "—");
    await p.click("#reset");
    await p.selectOption("#dataset", "1");
    assert.equal(await cost("bound"), "¥436.00");
    assert.equal(await p.locator("article").count(), 4);
    await p.selectOption("#filter", { index: 2 });
    assert.equal(await p.locator("article").count(), 0);
    assert.deepEqual(errors, []);
    console.log("offline comparison OK");
  } finally {
    await b.close();
  }
})();
