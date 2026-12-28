const assert = require("node:assert/strict");
const test = require("node:test");
const fs = require("node:fs");
const vm = require("node:vm");
const core = vm.createContext({});
vm.runInContext(fs.readFileSync(__dirname + "/core.js", "utf8"), core);

test("approval and replay", () => {
  let d = core.desk();
  d.plan("电脑");
  assert.equal(d.tickets.size, 0);
  d.finish(true);
  d.plan("电脑");
  d.finish(true);
  assert.equal(d.tickets.size, 1);
});
test("reject clears pending", () => {
  let d = core.desk();
  d.plan("空调");
  d.finish(false);
  assert.throws(() => d.finish(true));
  assert.equal(d.tickets.size, 0);
});
test("ambiguous request", () =>
  assert.equal(core.route("空调和电脑"), "review"));
