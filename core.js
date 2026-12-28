function route(text) {
  const matches = Object.entries({
    IT: /投影|电脑|网络/,
    Facilities: /空调|照明|水管/,
  }).filter(([, rule]) => rule.test(text));
  if (matches.length !== 1 || /不要|取消|删除/.test(text)) return "review";
  return matches[0][0];
}
function desk() {
  const tickets = new Map(),
    log = [];
  let pending = null;
  function plan(text, team = route(text)) {
    pending = null;
    if (!text.trim() || team === "review" || team !== route(text)) {
      log.push("人工分流 · 无法唯一确认队列");
      return;
    }
    pending = { team, text: text.trim() };
    log.push("等待审批 → " + team + " / " + pending.text);
  }
  function finish(yes) {
    if (!pending) throw Error("没有待审批操作");
    const { team, text } = pending;
    pending = null;
    if (!yes) return log.push("退回 · 无写入");
    if (tickets.has(text)) return log.push("已存在 · 跳过重复提交");
    tickets.set(text, { id: tickets.size + 1, team, text });
    log.push("已写入 #" + tickets.size);
  }
  return {
    plan,
    finish,
    get active() {
      return !!pending;
    },
    tickets,
    log,
  };
}
