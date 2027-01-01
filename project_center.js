// Project selection is scoped to this login. The server resolves every selection.
const currentProject = item("select", ""),
  currentAssistant = item("select", "");
const projectHeaders = () => ({ "X-Project": currentProject.value });
function projectAPI(path, body, method) {
  return api(path, body, method, projectHeaders());
}
function projectGraph(host, steps) {
  const graph = item("ol", "");
  graph.className = "projectGraph";
  for (const text of steps) graph.append(item("li", text));
  host.append(graph);
}
(() => {
  const center = item("div", ""),
    bar = item("div", ""),
    panel = item("div", ""),
    hint = item("small", "");
  center.id = "projectCenter";
  center.hidden = true;
  bar.className = "row";
  currentProject.id = "workspaceProject";
  currentAssistant.id = "workspaceAgent";
  const label = (text, control) => {
    const el = item("label", text + " ");
    el.append(control);
    return el;
  };
  const switcher = label("项目助手", currentAssistant);
  const tools = button("项目管理", () => run(openPanel));
  bar.append(label("短片项目", currentProject), switcher, tools, hint);
  center.append(bar, panel);
  $("views").after(center);
  document.head.append(
    item(
      "style",
      `
#projectCenter{padding:16px 0;border-bottom:1px solid #36505c;overflow-wrap:anywhere}
#flowTrial:not(:empty){border-left:2px solid #7ce1be;padding-left:12px;margin:14px 0}
#flowTrial button,#flowVersions button{display:block;margin-top:14px}
#flowTrial p{margin:8px 0}
#projectCenter summary{cursor:pointer;line-height:1.6}
#projectCenter details{margin-top:14px}
#projectCenter .benchRow{display:grid;grid-template-columns:minmax(62px,1fr) 2fr 82px;align-items:center;gap:8px;max-width:640px;margin:12px 0;font-variant-numeric:tabular-nums}
#projectCenter meter{width:100%;height:16px;min-width:0}
#projectCenter #knowledgePanel label{display:grid;gap:6px;margin:12px 0;max-width:680px}
#knowledgePanel textarea{min-height:95px}
#knowledgePanel :is(select,input,textarea){min-width:0;width:100%}
#impactPreview:not(:empty){border-left:2px solid #78dabe;margin-top:14px;padding-left:14px}
#followupPanel .totals{display:grid;gap:12px;grid-template-columns:repeat(auto-fit,minmax(min(100%,165px),1fr));margin:16px 0}
#followupPanel .totals strong{display:block;font-size:23px;color:#b4edd5;font-variant-numeric:tabular-nums}
#followupPanel button,#knowledgePanel button{display:block;margin:12px 0}
#trialPanel,#valuePanel{font-variant-numeric:tabular-nums;max-width:760px}
#projectCenter :is(#trialPanel,#valuePanel) label{display:grid;gap:6px;min-width:0}
#valuePanel .numbers{display:grid;gap:14px;grid-template-columns:repeat(auto-fit,minmax(min(100%,210px),1fr));margin:16px 0}
#valuePanel input{width:100%;min-width:0}
#valuePanel output{display:block;margin-top:16px}
#valuePanel strong{display:block;font-size:22px;line-height:1.55;color:#b4edd5}
#trialPanel button{margin:12px 12px 4px 0}
#trialPanel select{max-width:240px}
#trialPanel,#valuePanel,#followupPanel,#knowledgePanel,#projectConfig,#taskTrace{padding:12px 0;border-top:1px solid #43616b}
#projectCenter #projectConfig label,#projectCenter #taskTrace label{display:grid;gap:6px;margin:12px 0;max-width:650px}
#projectConfig input,#projectConfig select,#taskTrace select{width:100%;min-width:0}
#templateTrial:not(:empty),#traceLine{border-left:2px solid #78dabe;padding-left:16px;margin-top:16px}
#acceptanceReport{border-block:1px solid #43616b;padding:16px 0;margin:18px 0;font-variant-numeric:tabular-nums}
#acceptanceReport p{font-weight:600;margin:18px 0 4px;color:#b4edd5}
#acceptanceReport small{display:block;line-height:1.7;overflow-wrap:anywhere}
#acceptanceReport small:last-child{margin-top:20px}
#traceLine li{display:grid;grid-template-columns:minmax(84px,120px) 1fr;gap:8px;align-items:baseline;padding:7px 0;font-variant-numeric:tabular-nums}
#traceLine small{color:#b4d4dc}
#projectConfig button{display:block}
#projectConfig button,#taskTrace button,#confirmPurpose button{margin:10px 8px 0 0}
#projectCenter label{min-width:0;max-width:100%;margin:0;display:block}
#projectCenter select{max-width:100%;min-width:0}
#projectCenter section{margin:16px 0 0}
#projectCenter .manager{display:grid;gap:18px;align-items:start;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr))}
#projectCenter .manager>*{min-width:0}
#projectCenter .manager select,#projectCenter .manager input:not([type=checkbox]){width:100%;margin:6px 0 10px}
#stageOrder .row{cursor:grab;padding:6px 0;border-bottom:1px solid #36505c}
#stageOrder strong{margin-right:auto}
#stageOrder button{min-height:38px;padding:6px 10px}
#projectOutcomes{font-variant-numeric:tabular-nums;border-bottom:1px solid #36505c;padding-bottom:16px}
#projectOps{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,175px),1fr));gap:14px;padding:12px 0;border-top:1px solid #42606a}
#projectOps strong{display:block;font-size:22px;color:#b4edd5;margin-top:5px}
#branchFlow{border-left:2px solid #6ac6ab;padding-left:12px;margin:12px 0}
#projectOutcomes label{flex:1 1 190px}
#projectOutcomes output{display:block;margin-top:10px}
#projectCenter img{display:block;width:min(100%,280px);height:auto;border-radius:8px}
.projectGraph{display:flex;flex-wrap:wrap;list-style:none;padding:0;gap:6px;font-size:14px}
.projectGraph li{color:#b4edd5;display:flex;align-items:center;gap:6px}
.projectGraph li+li::before{content:"→";color:#9abac1}
#projectCenter input[type=checkbox]{width:auto}
@media(max-width:550px){#projectCenter .row label{width:100%}#projectCenter select{width:100%;margin-top:6px}}
`,
    ),
  );
  let info,
    last = "",
    urls = [];
  function clear() {
    panel.replaceChildren();
    urls.forEach((u) => URL.revokeObjectURL(u));
    urls = [];

    $("requestText").value = "";
    $("requestText").dispatchEvent(new Event("input"));
  }
  $("login").addEventListener("submit", () => {
    last = "";
    center.hidden = true;
    clear();
  });
  async function select() {
    clear();
    currentAssistant.replaceChildren(new Option("默认助手", ""));
    info = await projectAPI("/projects/catalog/info");
    for (const name of Object.keys(info.assistants))
      currentAssistant.add(new Option(name, name));
    switcher.hidden =
      role !== "submitter" || !Object.keys(info.assistants).length;
    tools.hidden = role === "submitter";
    tools.textContent = role === "admin" ? "项目管理" : "待我审批";
    hint.textContent = role === "submitter" ? "示例 · " + info.brief : "";
    last = key;
  }
  window.loadPreviewCenter = async () => {
    if (last === key && last) return;
    const projects = await api("/projects/catalog/spaces");
    currentProject.replaceChildren();
    for (const p of projects)
      currentProject.add(new Option(p.brand + " · " + p.title, p.id));
    center.hidden = !projects.length;
    if (projects.length) await select();
  };
  currentProject.onchange = () => run(select);
  currentAssistant.onchange = clear;
  async function openPanel() {
    panel.replaceChildren();
    const close = button("收起", () => panel.replaceChildren());
    if (role === "reviewer") {
      const rows = await projectAPI("/projects/reviews/open");
      if (!rows.length) panel.append(item("p", "当前项目没有待审批短片。"));
      for (const r of rows) {
        const card = item("section", ""),
          note = item("textarea", "");
        note.placeholder = "填写审批意见";
        note.setAttribute("aria-label", "审批意见");
        note.maxLength = 240;
        const photo = item("img", "");
        photo.alt = "待审批项目图片";
        const response = await fetch("/projects/" + r.id + "/file/image", {
          headers: { ...projectHeaders(), Authorization: "Bearer " + key },
        });
        if (!response.ok) throw Error("图片授权有变化，请刷新");
        photo.src = URL.createObjectURL(await response.blob());
        urls.push(photo.src);
        card.append(
          item("h3", r.plan.title + " · " + r.owner),
          item("small", "流程 V" + (r.plan.workflow_revision || 0)),
          photo,
          item("p", r.plan.lines.join(" / ")),
          item(
            "small",
            r.plan.refs.map((x) => x.source + " · " + x.quote).join("；"),
          ),
          item("p", "质检未报警 · " + r.plan.points + " 模拟点数"),
          note,
        );
        const controls = item("div", "");
        controls.className = "row";
        for (const approved of [true, false])
          controls.append(
            button(
              approved ? "同意并入队" : "退回修改",
              () =>
                run(async () => {
                  if (!note.value.trim()) throw Error("请填写审批意见");
                  await projectAPI("/projects/reviews/" + r.id + "/vote", {
                    approved,
                    note: note.value,
                  });
                  await openPanel();
                }),
              approved,
            ),
          );
        card.append(controls);
        panel.append(card);
      }
    } else if (role === "admin") {
      info = await projectAPI("/projects/catalog/info");
      const [models, assets, outcomes, health, versions, department] =
        await Promise.all(
          [
            "catalog/models",
            "assets/list",
            "catalog/outcomes",
            "catalog/health",
            "catalog/versions",
            "catalog/operations",
          ].map((path) => projectAPI("/projects/" + path)),
        );
      const summary = item("section", "");
      summary.id = "projectOutcomes";
      const pct = (n) => (n === null ? "暂无结果" : n + "%");
      summary.append(
        item("h3", "交付概览 · 本项目全部版本"),
        item(
          "strong",
          "已交付 " +
            outcomes.done +
            " 条 · 处理中 " +
            outcomes.pending +
            " 条 · 返工或退回 " +
            outcomes.returned +
            " 条 · 失败 " +
            outcomes.failed +
            " 条",
        ),
        item(
          "p",
          "交付率 " +
            pct(outcomes.delivery_rate) +
            "　返工率 " +
            pct(outcomes.return_rate) +
            "　重试 " +
            outcomes.retried +
            " 条",
        ),
        item(
          "small",
          "按当前已有结果的 " +
            outcomes.closed +
            " 条计算比例，处理中不计入。累计 " +
            outcomes.points +
            " 模拟点数。" +
            (outcomes.median_render_ms === null
              ? "暂无制作耗时。"
              : "制作耗时中位数 " +
                (outcomes.median_render_ms / 1000).toFixed(2) +
                " 秒。"),
        ),
      );
      const ops = outcomes.operations,
        strip = item("div", "");
      strip.id = "projectOps";
      const seconds = (n) => (n === null ? "暂无样本" : n + " 秒");
      for (const [title, value] of [
        ["确认后完成率", pct(ops.completion_rate)],
        ["转人工审批率", pct(ops.review_rate)],
        ["确认至交付中位数", seconds(ops.median_seconds)],
        ["审批耗时中位数", seconds(ops.approval_seconds)],
      ]) {
        const cell = item("div", "");
        cell.append(item("small", title), item("strong", value));
        strip.append(cell);
      }
      summary.append(
        strip,
        item(
          "small",
          "员工已确认 " +
            ops.confirmed +
            " 单，含等待中的任务。其中 " +
            ops.submitted +
            " 单送审，" +
            ops.delivered +
            " 单交付。",
        ),
      );
      summary.append(valuePanel(label));
      const feedback = outcomes.feedback || {};
      summary.append(
        item("h3", "交付反馈"),
        item(
          "p",
          "可以使用 " +
            (feedback.accepted || 0) +
            " 条 · 待处理 " +
            (feedback.open || 0) +
            " 条 · 已处理 " +
            (feedback.resolved || 0) +
            " 条",
        ),
      );
      if (assets.active && feedback.open) {
        const labels = {
          copy: "脚本",
          source: "引用",
          image: "图片",
          video: "视频",
        };
        for (const issue of await projectAPI("/projects/catalog/feedback")) {
          const note = item("textarea", "");
          note.maxLength = 250;
          note.placeholder = "记录核对结果和处理措施";
          note.setAttribute("aria-label", "处理措施");
          summary.append(
            item(
              "strong",
              labels[issue.category] + " · " + issue.job.slice(0, 8),
            ),
            item("p", issue.note),
            note,
            button("记录处理结果", () =>
              run(async () => {
                if (!note.value.trim()) throw Error("请先填写处理措施");
                await projectAPI("/projects/catalog/feedback/" + issue.job, {
                  action: note.value.trim(),
                });
                await openPanel();
              }),
            ),
          );
        }
      }
      if (assets.active && feedback.resolved) {
        const history = await projectAPI("/projects/catalog/checks");
        const latest = new Set();
        const rows = item("div", "");
        rows.id = "projectChecks";
        rows.append(
          item("h3", "反馈回归"),
          item(
            "small",
            "按问题类型复查已交付内容。自动检查仅覆盖可量化项目，仍需人工确认。",
          ),
        );
        for (const entry of history) {
          const row = item("div", "");
          row.className = "row";
          row.append(
            item(
              "strong",
              entry.job.slice(0, 8) +
                " · " +
                { video: "视频", copy: "脚本", source: "引用", image: "图片" }[
                  entry.category
                ],
            ),
          );
          if (entry.revision)
            row.append(
              item(
                "span",
                "第 " +
                  entry.revision +
                  " 次 · " +
                  (entry.passed ? "通过" : "需核对") +
                  " · " +
                  entry.detail,
              ),
              item("small", "配置 " + entry.policy.slice(0, 8)),
            );
          if (!latest.has(entry.job)) {
            latest.add(entry.job);
            row.append(
              button(entry.revision ? "重新检查" : "运行检查", () =>
                run(async () => {
                  await projectAPI("/projects/catalog/checks/" + entry.job, {});
                  await openPanel();
                }),
              ),
            );
          }
          rows.append(row);
        }
        summary.append(rows);
      }
      const monitor = item("section", "");
      monitor.id = "projectHealth";
      const reasons = {
        failed: "重试已停止，请人工核查",
        expired: "等待接管，请检查执行服务",
        manual: "直接执行耗时较长，请核查",
        slow: "生成已超过一分钟",
        backlog: "排队已超过一分钟",
        retry: "等待自动重试",
      };
      function showHealth(h) {
        monitor.replaceChildren(
          item("h3", "任务队列 · 当前项目"),
          item(
            "strong",
            "排队 " +
              h.waiting +
              " · 生成中 " +
              h.running +
              " · 待接管 " +
              h.expired +
              " · 失败 " +
              h.failed,
          ),
          item(
            "p",
            "最长排队 " +
              h.oldest_seconds +
              " 秒 · " +
              (h.total_alerts
                ? "需关注 " +
                  h.total_alerts +
                  " 单" +
                  (h.total_alerts > 20 ? "（显示前 20 单）" : "")
                : "暂无告警"),
          ),
        );
        for (const a of h.alerts)
          monitor.append(
            item(
              "p",
              a.id.slice(0, 8) +
                " · " +
                reasons[a.reason] +
                " · 已尝试 " +
                a.attempt +
                " 次",
            ),
          );
        monitor.append(
          button("刷新队列", () =>
            run(async () =>
              showHealth(await projectAPI("/projects/catalog/health")),
            ),
          ),
        );
      }
      showHealth(health);
      const costs = item("details", ""),
        bench = item("details", "");
      costs.id = "deptCost";
      bench.id = "modelBench";
      costs.append(
        item(
          "summary",
          "部门本月自动路由 · " +
            department.used +
            " / " +
            department.cap +
            " 点",
        ),
        item(
          "p",
          "UTC 月份 · 各项目独立限额。含失败消耗，模拟点数不折算现金。",
        ),
      );
      for (const d of department.projects) {
        costs.append(
          item(
            "strong",
            d.title +
              " · " +
              d.used +
              " / " +
              d.cap +
              " 点" +
              (d.warning ? " · 额度预警" : ""),
          ),
        );
        costs.append(
          item(
            "p",
            d.models
              .map(
                (m) => m.alias + " " + m.requests + " 次 / " + m.units + " 点",
              )
              .join("，") || "暂无自动路由",
          ),
        );
        if (d.delivered)
          costs.append(
            item(
              "p",
              "本月发起且已交付 " +
                d.delivered +
                " 单，平均每单分摊 " +
                d.units_per_delivery +
                " 点",
            ),
          );
      }
      panel.append(
        summary,
        modelMonitor(),
        trialPanel(label),
        followupPanel(),
        knowledgePanel(label, openPanel),
        tracePanel(label),
        templatePanel(label, openPanel),
        monitor,
        costs,
      );
      if (department.benchmark) {
        const sample = department.benchmark;
        bench.append(
          item(
            "summary",
            "跨行业评测 · " + sample.overall.total + " 条公开样例",
          ),
        );
        const filter = item("select", ""),
          scores = item("div", "");
        const titles = {
          "cafe-summer": "咖啡零售",
          "clock-store": "挂钟上新",
          "clock-guide": "陈列培训",
          "shift-brief": "仓库交接",
          "time-class": "钟表教学",
        };
        filter.add(new Option("全部项目", ""));
        for (const k of Object.keys(sample.projects))
          filter.add(new Option(titles[k] || k, k));
        function report() {
          const group = sample.projects[filter.value] || sample.overall;
          scores.replaceChildren();
          for (const x of group.scores) {
            const row = item("div", ""),
              bar = item("meter", "");
            row.className = "benchRow";
            const title = {
              rules: "仅规则",
              planner: "加 Qwen",
              semantic: "加 BGE",
            }[x.route];
            bar.max = group.total;
            bar.value = x.correct;
            bar.setAttribute("aria-label", title + "正确数");
            row.append(
              item("strong", title),
              bar,
              item("span", x.correct + " / " + group.total),
            );
            scores.append(
              row,
              item(
                "small",
                "调用模型 " +
                  x.calls +
                  " 次 · " +
                  group.negative +
                  " 条应拦截，误放 " +
                  x.false_accept +
                  " 条",
              ),
            );
            if (x.route !== "rules")
              scores.append(
                item(
                  "p",
                  "启用追问前后 · 首次正确 " +
                    x.raw_correct +
                    " → " +
                    x.correct +
                    " · 错误分流 " +
                    x.raw_wrong +
                    " → " +
                    x.wrong +
                    " · 正例待澄清 " +
                    x.withheld +
                    " 条",
                ),
              );
          }
        }
        filter.onchange = report;
        report();
        bench.append(
          item(
            "p",
            "离线用途分类，含开发样本。正确数按首次结果统计，正例追问不算答对。",
          ),
          label("样例范围", filter),
          scores,
        );
        panel.append(bench);
      }
      const columns = item("div", "");
      columns.className = "manager";
      panel.append(columns);
      const form = item("section", ""),
        registry = item("section", ""),
        library = item("section", "");
      const setup = item("section", ""),
        side = item("div", "");
      side.append(registry, library);
      columns.append(form, setup, side);
      const name = item("input", "");
      name.placeholder = "例如 门店培训助手";
      name.id = "assistantName";
      name.maxLength = 32;
      const choices = (values) => {
        const s = item("select", "");
        values.forEach((v) => s.add(new Option(v, v)));
        return s;
      };
      const purpose = choices(info.profiles),
        model = choices(models.registered);
      for (const opt of purpose.options)
        opt.textContent = info.titles[opt.value];
      if (info.profiles.length > 1)
        purpose.add(new Option("全部用途，按需求匹配", ""));
      for (const opt of model.options)
        if (opt.value === "auto") opt.textContent = "自动选择 · 按项目策略";
      model.prepend(new Option("仅用规则", ""));
      model.selectedIndex = 0;
      const permit = choices(["允许制作", "仅审稿"]),
        review = choices([
          "全部审批",
          "按项目点数分流",
          "模型建议或达到点数线时审批",
        ]);
      const stages = ["focus", "inspect", "search"],
        names = { focus: "清晰度", inspect: "图片比对", search: "检索资料" };
      const order = item("div", ""),
        effect = choices(["直接切换", "淡入淡出"]);
      order.id = "stageOrder";
      let dragged;
      function move(from, to) {
        if (from < 0 || to < 0 || to >= stages.length) return;
        stages.splice(to, 0, stages.splice(from, 1)[0]);
        resetTrial();
        redraw();
      }
      const flow = item("div", "");
      const branches = item("div", ""),
        menus = new Map();
      branches.id = "branchFlow";
      review.id = "reviewCondition";
      review.setAttribute("aria-label", "审批条件");
      flow.setAttribute("aria-live", "polite");
      for (const k of info.profiles) {
        const menu = choices(["沿用审批条件", "必须审批", "只生成方案"]);
        menu.onchange = () => redraw();
        menus.set(k, menu);
        branches.append(
          label(info.titles[k] + " · " + info.points[k] + " 点", menu),
        );
      }
      const active = () => (purpose.value ? [purpose.value] : info.profiles);
      const branch = (k) =>
        ["inherit", "review", "draft"][menus.get(k).selectedIndex];
      const redraw = () => {
        flow.replaceChildren();
        order.replaceChildren();
        stages.forEach((key, i) => {
          const row = item("div", "");
          row.draggable = true;
          row.className = "row";
          row.ondragstart = () => {
            dragged = key;
          };
          row.ondragend = () => {
            dragged = undefined;
          };
          row.ondragover = (e) => e.preventDefault();
          row.ondrop = (e) => {
            e.preventDefault();
            move(stages.indexOf(dragged), i);
            dragged = undefined;
          };
          row.append(item("strong", i + 1 + " · " + names[key]));
          for (const delta of [-1, 1]) {
            const title = delta < 0 ? "上移" : "下移";
            const control = button(title, () => {
              move(i, i + delta);
              order.children[i + delta]
                .querySelector("button:not(:disabled)")
                .focus();
            });
            control.setAttribute("aria-label", title + names[key]);
            control.disabled = i + delta < 0 || i + delta >= stages.length;
            row.append(control);
          }
          order.append(row);
        });
        review.disabled = effect.disabled = !!permit.selectedIndex;
        branches.hidden = !!permit.selectedIndex;
        projectGraph(
          flow,
          stages.map((k) => names[k]),
        );
        for (const [k, menu] of menus) {
          menu.parentElement.hidden = !active().includes(k);
          if (!active().includes(k)) continue;
          const draft = permit.selectedIndex || branch(k) === "draft";
          const locked = info.review_checks.some((c) => c.items.includes("*"));
          const needs =
            locked ||
            branch(k) === "review" ||
            !review.selectedIndex ||
            info.points[k] >= info.review_at;
          const conditional =
            info.review_checks.length ||
            (review.selectedIndex === 2 && model.value);
          const path = draft
            ? "仅交付方案"
            : needs
              ? "员工确认 → 人工审批 → 生成短片"
              : conditional
                ? "员工确认 → 按条件送审 → 生成短片"
                : "员工确认 → 生成短片";
          flow.append(item("p", info.titles[k] + " · " + path));
          if (!draft)
            for (const check of info.review_checks)
              flow.append(item("small", check.reason));
        }
      };
      purpose.onchange =
        model.onchange =
        permit.onchange =
        review.onchange =
          redraw;
      redraw();
      const refs = info.sources.map((k) => {
        const box = item("input", "");
        box.type = "checkbox";
        box.checked = true;
        box.value = k;
        return box;
      });
      form.append(
        item("h3", "项目助手"),
        label("名称", name),
        label("用途", purpose),
        label("模型", model),
        item("small", "可用知识来源"),
        ...refs.map((c) => label(info.docs[c.value] || c.value, c)),
        item("h3", "已配置助手"),
      );
      setup.append(
        item("h3", "制作流程"),
        item("small", "拖动或用按钮排序。清晰度不达标时立即停止。"),
        order,
        label("执行权限", permit),
        label("转场", effect),
        label("审批条件", review),
        branches,
        item("strong", "执行预览"),
        flow,
        item("p", "发布后，已确认的任务沿用原方案。未确认的旧方案需重新提交。"),
      );
      const trial = item("div", ""),
        history = item("details", "");
      trial.id = "flowTrial";
      trial.setAttribute("aria-live", "polite");
      const request = () => ({
        name: name.value.trim(),
        expected: info.expected,
        profiles: purpose.value ? [purpose.value] : info.profiles,
        sources: refs.filter((c) => c.checked).map((c) => c.value),
        tools: permit.selectedIndex ? ["search", "inspect"] : info.tools,
        model: model.value,
        review: !review.selectedIndex,
        review_model: review.selectedIndex === 2,
        branches: permit.selectedIndex
          ? {}
          : Object.fromEntries(active().map((k) => [k, branch(k)])),
        stages,
        transitions: !permit.selectedIndex && !!effect.selectedIndex,
      });
      const resetTrial = () => trial.replaceChildren();
      for (const host of [form, setup])
        host.addEventListener("input", resetTrial);
      const stage = button(
        "保存草稿并试跑",
        () =>
          run(async () => {
            resetTrial();
            const config = request(),
              stamp = JSON.stringify(config);
            const test = await projectAPI(
              "/projects/catalog/versions/test",
              config,
            );
            trial.append(
              item("strong", "试跑通过 · 未发布"),
              item(
                "p",
                "以用途标题核对脚本、引用和审批条件，不调用模型或制作成片。",
              ),
            );
            for (const r of test.results)
              trial.append(
                item(
                  "p",
                  r.title +
                    " · " +
                    r.rule +
                    (r.model && r.model !== r.rule
                      ? " · 模型匹配时" + r.model
                      : ""),
                ),
                item("small", r.lines.join(" / ")),
              );
            trial.append(
              button(
                "发布为 V" + (versions.revision + 1),
                () =>
                  run(async () => {
                    if (JSON.stringify(request()) !== stamp)
                      throw Error("配置已变化，请重新试跑");
                    await projectAPI(
                      "/projects/catalog/versions/publish/" + test.id,
                      {},
                    );
                    await openPanel();
                    $("alert").textContent = "流程已发布";
                  }),
                true,
              ),
            );
          }),
        true,
      );
      setup.append(stage, trial);
      history.id = "flowVersions";
      history.append(item("summary", "发布记录 · 当前 V" + versions.revision));
      if (!versions.versions.length)
        history.append(item("p", "首次发布后可在此恢复历史版本。"));
      for (const v of versions.versions) {
        history.append(
          item("p", "V" + v.seq + " · " + v.action + " · " + v.actor),
          item("small", new Date(v.at * 1000).toLocaleString()),
        );
      }
      const targets = versions.versions.filter((v) => v.can_restore);
      if (targets.length) {
        const restore = choices(targets.map((v) => "V" + (v.seq - 1)));
        history.append(
          label("恢复整个项目的助手配置", restore),
          item(
            "p",
            "将覆盖当前全部助手，清除未发布草稿，并生成新版本。V0 对应首次发布前的配置。",
          ),
          button("确认恢复为新版本", () =>
            run(async () => {
              await projectAPI("/projects/catalog/versions/restore", {
                expected: info.expected,
                target: Number(restore.value.slice(1)),
              });
              await openPanel();
              $("alert").textContent = "已恢复历史配置";
            }),
          ),
        );
      }
      setup.append(history);
      registry.append(
        item("h3", "模型与用量"),
        item("p", "已保存方案 · " + ops.calls + " 次模型返回"),
        item(
          "small",
          ops.calls
            ? Object.entries(ops.by_model)
                .map(([k, v]) => k + " × " + v)
                .join("、") +
                " · " +
                (ops.estimated_cny === null
                  ? ops.unpriced_plans + " 条缺单价或用量，无法合计"
                  : "估算 ¥" + ops.estimated_cny)
            : "暂无模型调用记录",
        ),
        item("h3", "项目总用量 · 含注册探测"),
        item(
          "strong",
          "自动路由剩余 " +
            models.budget.remaining +
            " / " +
            models.budget.cap +
            " 点",
        ),
        item(
          "small",
          models.budget.period + " · 按 UTC 月份重置，仅统计自动选择的调用。",
        ),
        item("p", models.calls + " 次返回 · " + models.tokens + " token"),
        item(
          "p",
          "已定价估算 ¥" +
            models.estimated +
            " · 未定价 " +
            models.unpriced +
            " 次",
        ),
      );
      if (!models.available.length)
        registry.append(item("small", "未配置本地模型，当前使用规则。"));
      for (const alias of models.available)
        registry.append(
          item(
            "p",
            alias + (models.registered.includes(alias) ? " · 已登记" : ""),
          ),
          button("探测并登记模型", () =>
            run(async () => {
              const result = await projectAPI(
                "/projects/catalog/models/" + encodeURIComponent(alias),
                {},
              );
              await openPanel();
              $("alert").textContent =
                "模型可用 · " + result.elapsed_ms + " ms";
            }),
          ),
        );
      if (!Object.keys(info.assistants).length)
        form.append(item("small", "发布后，员工可在本项目选择助手。"));
      for (const [n, a] of Object.entries(info.assistants))
        form.append(
          item(
            "p",
            n +
              " · " +
              a.profiles.map((k) => info.titles[k] || k).join("、") +
              " · " +
              (a.model || "规则") +
              " · " +
              (a.transitions ? "淡入淡出" : "直接切换") +
              Object.entries(a.branches || {})
                .filter(([, v]) => v !== "inherit")
                .map(
                  ([k, v]) =>
                    " · " +
                    info.titles[k] +
                    (v === "draft" ? "仅方案" : "需审批"),
                )
                .join(""),
          ),
          button("编辑 " + n, () => run(async () => loadFlow(n, a))),
        );
      function loadFlow(n, a) {
        if (
          a.profiles.some((k) => !menus.has(k)) ||
          (a.profiles.length > 1 &&
            a.profiles.length !== info.profiles.length) ||
          (a.model && !models.registered.includes(a.model)) ||
          a.sources.some((k) => !info.sources.includes(k))
        )
          throw Error("助手的用途、模型或资料已变化，请重新配置");
        name.value = n;
        purpose.value = a.profiles.length === 1 ? a.profiles[0] : "";
        model.value = a.model;
        permit.selectedIndex = a.tools.includes("render") ? 0 : 1;
        effect.selectedIndex = a.transitions ? 1 : 0;
        review.selectedIndex = a.review ? 0 : a.review_model ? 2 : 1;
        for (const [k, menu] of menus)
          menu.selectedIndex = ["inherit", "review", "draft"].indexOf(
            a.branches?.[k] || "inherit",
          );
        stages.splice(0, stages.length, ...a.stages);
        refs.forEach((c) => (c.checked = a.sources.includes(c.value)));
        resetTrial();
        redraw();
        name.focus();
      }
      if (versions.draft) {
        const draft = versions.draft;
        form.append(
          button("载入草稿 · " + draft.name, () =>
            run(async () => loadFlow(draft.name, draft.config)),
          ),
        );
      }
      library.append(
        item("h3", "项目资产"),
        item("p", assets.license),
        item("small", "图片摘要 " + assets.photo.slice(0, 12) + "…"),
        item("p", assets.documents.map((d) => d.title).join(" / ")),
        item("p", "可访问成片 " + assets.videos.length + " 条"),
      );
      if (assets.active) {
        const ack = item("input", "");
        ack.type = "checkbox";
        library.append(
          label("确认撤回本项目图片及关联交付权限，无法在此恢复", ack),
          button("撤回授权", () =>
            run(async () => {
              if (!ack.checked) throw Error("请先确认撤回范围");
              await projectAPI(
                "/projects/assets/" + assets.photo + "/revoke",
                {},
              );
              await openPanel();
            }),
          ),
        );
      } else library.append(item("strong", "授权已撤回"));
    }
    panel.append(close);
  }
})();

function tracePanel(label) {
  const root = item("details", ""),
    body = item("div", "");
  root.id = "taskTrace";
  root.append(item("summary", "任务追踪 · 决策、审批与交付"), body);
  const names = {
    planning: "规划中",
    received: "收到需求",
    routing: "开始匹配用途",
    inference: "模型返回",
    uncertain: "等待确认用途",
    answered: "已选择用途",
    abandoned: "已放弃",
    clarify: "已拦截或需澄清",
    pending: "待员工确认",
    review: "待审批",
    submitted: "已送审",
    confirmed: "员工已确认",
    approved: "审批通过",
    rejected: "退回",
    rework: "需要返工",
    running: "开始制作",
    scheduled: "已入队",
    queued: "排队中",
    delivered: "完成交付",
    done: "已交付",
    failed: "制作失败",
    stopped: "已停止",
    duplicate: "重复请求",
    search: "检索",
    inspect: "图片质检",
    render: "渲染",
    start: "开始",
    ok: "完成",
    denied: "未授权",
    reserve: "预扣点数",
    plan: "匹配方案",
    rules: "规则",
    model: "模型",
    feedback: "反馈",
    error: "请求失败",
    draft: "生成候选稿",
    draft_ready: "候选稿完成",
    cover: "封面",
    motion: "动态背景",
    video: "视频",
    source: "引用",
    script: "脚本",
    color: "调色",
    export: "导出",
    image: "图片",
    resolved: "已处理",
    low_gap: "候选得分接近",
    intent_conflict: "模型与用途线索冲突",
    model_clarify: "模型建议追问",
    missing_gap: "缺少候选分数",
    trial_accept: "试验组跳过追问",
    accept: "通过",
  };
  const describe = (v) =>
    v
      .split(":")
      .map((k) => names[k] || k)
      .join(" · ");
  root.ontoggle = () => {
    if (root.open) run(load);
  };
  async function load() {
    const rows = await projectAPI("/projects/catalog/traces");
    const pick = item("select", ""),
      view = item("div", ""),
      reload = button("刷新记录", () => run(load));
    if (!rows.length) {
      body.replaceChildren(
        item("p", "暂无新请求。员工提交需求后可以在这里查看处理经过。"),
        reload,
      );
      return;
    }
    for (const r of rows)
      pick.add(
        new Option(
          new Date(r.at * 1000).toLocaleString() +
            " · " +
            r.id.slice(0, 8) +
            " · " +
            describe(r.state),
          r.id,
        ),
      );
    pick.onchange = () => run(() => show(pick.value));
    body.replaceChildren(label("最近 50 条请求", pick), reload, view);
    async function show(key) {
      view.replaceChildren();
      const x = await projectAPI("/projects/catalog/traces/" + key);
      view.append(
        item("h3", (x.title || "用途判断") + " · " + describe(x.state)),
        item(
          "p",
          "流程 V" +
            x.flow +
            " · 模板 T" +
            x.edition +
            " · " +
            (x.credit ? x.credit.units + " 预扣点数" : "未扣自动路由点数"),
        ),
      );
      if (x.parent)
        view.append(
          button("查看上次追问 " + x.parent.slice(0, 8), () =>
            run(async () => {
              pick.value = x.parent;
              await show(x.parent);
            }),
          ),
        );
      if (x.child)
        view.append(
          button("查看后续任务 " + x.child.slice(0, 8), () =>
            run(async () => {
              pick.value = x.child;
              await show(x.child);
            }),
          ),
        );
      for (const u of x.usage || []) {
        view.append(
          item(
            "p",
            u.model +
              " · 输入 " +
              (u.input ?? "未知") +
              " / 输出 " +
              (u.output ?? "未知") +
              " token",
          ),
        );
        if (u.gate)
          view.append(
            item(
              "p",
              describe(u.gate.result) +
                " · 候选分差 " +
                (u.decision_gap?.toFixed(4) ?? "未知") +
                " · 门槛 " +
                u.gate.minimum,
            ),
          );
      }
      if (x.usage)
        view.append(
          item(
            "small",
            x.estimated_cny == null
              ? "未定价，无法估算费用"
              : "估算 ¥" + x.estimated_cny,
          ),
        );
      if (x.references)
        view.append(
          item(
            "p",
            "引用 " +
              (x.references
                .map(
                  (r) =>
                    r.id +
                    " · K" +
                    (r.revision || 0) +
                    " · " +
                    r.digest.slice(0, 8),
                )
                .join("，") || "暂无") +
              " · " +
              (x.review ? "需要审批" : "无需审批"),
          ),
        );
      if (x.evidence || x.structure || x.shot_review) {
        const box = item("section", "");
        box.id = "acceptanceReport";
        box.append(item("h3", "交付核验"));
        if (x.evidence) {
          const e = x.evidence;
          box.append(
            item("p", `原文引用　${e.verified} / ${e.total} 句逐字一致`),
            item(
              "small",
              e.attribution
                .map((a) => `第 ${a.line} 句来自 ${a.id} 第 ${a.part + 1} 段`)
                .join("，"),
            ),
          );
        }
        if (x.structure) {
          const s = x.structure;
          box.append(
            item("p", `图像结构　${s.flagged} 处待复核`),
            item(
              "small",
              `边缘保留 ${s.retention === null ? "无可比边缘" : (s.retention * 100).toFixed(2) + "%"} · 缺失 ${s.lost} · 新增 ${s.added}`,
            ),
          );
        }
        if (x.shot_review) {
          const v = x.shot_review;
          box.append(
            item("p", `成片检查　${v.shots.length} 个镜头 · ${v.frames} 帧`),
            item(
              "small",
              v.shots
                .map((s) => `${s.start} 秒起 · ${s.ok ? "未见异常" : "请复核"}`)
                .join("　"),
            ),
          );
        }
        box.append(
          item(
            "small",
            "仅核对引用、边缘和画面变化。请人工确认内容与业务要求一致。",
          ),
        );
        view.append(box);
      }
      const line = item("ol", "");
      line.id = "traceLine";
      for (const e of x.events) {
        const row = item("li", "");
        row.append(
          item("small", "+" + (e.offset_ms / 1000).toFixed(2) + " 秒"),
          item("span", describe(e.event) + " · " + e.actor),
        );
        line.append(row);
      }
      view.append(
        line,
        button("下载追踪记录", () => {
          const a = document.createElement("a");
          a.download = "trace-" + x.id + ".json";
          a.href = URL.createObjectURL(
            new Blob([JSON.stringify(x, null, 2)], {
              type: "application/json",
            }),
          );
          a.click();
          setTimeout(() => URL.revokeObjectURL(a.href), 5000);
        }),
      );
    }
    await show(pick.value);
  }
  return root;
}

function followupPanel() {
  const panel = item("details", ""),
    body = item("div", "");
  panel.id = "followupPanel";
  panel.append(item("summary", "追问结果 · 交付、放弃与纠错"), body);
  panel.ontoggle = () => {
    if (panel.open) run(load);
  };
  async function load() {
    const d = await projectAPI("/projects/catalog/followups");
    const grid = item("div", "");
    grid.className = "totals";
    const pct = (n) => (n === null ? "暂无样本" : n + "%");
    for (const [title, n, k, total] of [
      ["追问后交付率", d.completion_rate, d.delivered, d.total],
      ["主动放弃率", d.abandon_rate, d.abandoned, d.total],
      ["员工纠正率", d.correction_rate, d.corrected, d.labeled],
    ]) {
      const cell = item("div", "");
      cell.append(
        item("small", title),
        item("strong", pct(n)),
        item("small", k + " / " + total + " 单"),
      );
      grid.append(cell);
    }
    body.replaceChildren(
      item(
        "p",
        "本项目累计追问 " +
          d.total +
          " 单 · 已选择用途 " +
          d.answered +
          " 单 · 等待回答 " +
          d.waiting +
          " 单",
      ),
      grid,
      item(
        "small",
        "交付和放弃按全部追问计算。关闭页面仍记为等待回答。纠正率只比较有明确模型预测和员工选择的记录。",
      ),
      button("刷新追问结果", () => run(load)),
    );
    if (!d.labeled) return;
    const names = {
      direct: "采纳模型建议",
      conflict: "仅线索冲突时追问",
      current: "实际执行策略",
    };
    body.append(
      item("h3", "历史决策回放"),
      item(
        "p",
        "仅回放已回答的追问。员工选择作对照，不能代表全部请求。原请求自动路由共预扣 " +
          d.units +
          " 点。",
      ),
    );
    for (const r of d.replay)
      body.append(
        item(
          "p",
          names[r.strategy] +
            " · 一致 " +
            r.right +
            " · 不一致 " +
            r.wrong +
            " · 追问 " +
            r.ask,
        ),
      );
    body.append(
      button("下载复测样本", () => {
        const a = document.createElement("a");
        a.download = "followup-replay.json";
        a.href = URL.createObjectURL(
          new Blob([JSON.stringify(d, null, 2)], { type: "application/json" }),
        );
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      }),
    );
  }
  return panel;
}

function knowledgePanel(label, refresh) {
  const root = item("details", ""),
    body = item("div", "");
  root.id = "knowledgePanel";
  root.append(item("summary", "知识资料 · 版本、有效期与影响范围"), body);
  root.ontoggle = () => {
    if (root.open) run(load);
  };
  async function load() {
    const docs = await projectAPI("/projects/catalog/knowledge");
    if (!docs.length) {
      body.replaceChildren(item("p", "本项目没有登记资料。"));
      return;
    }
    const select = item("select", ""),
      editor = item("div", "");
    for (const d of docs)
      select.add(new Option(d.source + " · K" + d.revision, d.id));
    body.replaceChildren(label("选择资料", select), editor);
    function draw() {
      const d = docs.find((x) => x.id === select.value);
      const state = { active: "有效", expired: "已过期", withdrawn: "已撤回" };
      const history = item("details", "");
      history.append(item("summary", "查看历史版本摘要"));
      for (const h of d.history)
        history.append(
          item(
            "p",
            "K" +
              h.rev +
              " · " +
              { publish: "发布", withdraw: "撤回", initial: "初始版本" }[
                h.action
              ] +
              (h.at
                ? " · " +
                  new Date(h.at * 1000).toLocaleString() +
                  " · " +
                  h.actor
                : "") +
              " · " +
              h.digest.slice(0, 12),
          ),
        );
      editor.replaceChildren(
        item(
          "strong",
          state[d.state] +
            (d.expires
              ? " · 到期 " + new Date(d.expires * 1000).toLocaleString()
              : ""),
        ),
        history,
      );
      if (d.state === "withdrawn") return;
      const action = item("select", ""),
        text = item("textarea", ""),
        expiry = item("input", ""),
        preview = item("div", "");
      action.add(new Option("发布新版本", "publish"));
      action.add(new Option("撤回资料", "withdraw"));
      text.value = d.text;
      text.maxLength = 4000;
      expiry.type = "datetime-local";
      if (d.expires) {
        const date = new Date(d.expires * 1000);
        expiry.value = new Date(date - date.getTimezoneOffset() * 60000)
          .toISOString()
          .slice(0, 16);
      }
      preview.id = "impactPreview";
      preview.setAttribute("aria-live", "polite");
      const fields = item("div", "");
      fields.append(
        label("原文 · 用「｜」分隔片段", text),
        label("到期时间 · 本机时区，留空长期有效", expiry),
        item(
          "small",
          "用「字段＝值」标注项目统一事实。同名字段值冲突时将暂停发布。",
        ),
      );
      action.onchange = () => (fields.hidden = action.value === "withdraw");
      editor.oninput = () => preview.replaceChildren();
      const read = () => ({
        document: d.id,
        expected: d.revision,
        action: action.value,
        text: text.value,
        expires: expiry.value ? new Date(expiry.value).getTime() / 1000 : null,
      });
      editor.append(
        label("操作", action),
        fields,
        button("预览影响范围", () =>
          run(async () => {
            preview.replaceChildren();
            const req = read(),
              r = await projectAPI("/projects/catalog/knowledge/preview", req);
            preview.append(
              item(
                "strong",
                "将影响 " + r.count + " 单 · " + r.templates.length + " 个用途",
              ),
              item("p", r.templates.join("、") || "没有模板引用此资料"),
            );
            if (r.tasks.length)
              preview.append(
                item(
                  "small",
                  "任务编号前八位（最多 20 条） " +
                    r.tasks.map((k) => k.slice(0, 8)).join("、"),
                ),
              );
            preview.append(
              item(
                "p",
                "引用此版本的任务将停止审批、制作与下载，项目草稿会清空。" +
                  (req.action === "withdraw"
                    ? "撤回后不能在这里恢复。"
                    : "已下载文件不受影响。"),
              ),
              button(
                req.action === "withdraw"
                  ? "确认撤回资料"
                  : "确认发布 K" + (d.revision + 1),
                () =>
                  run(async () => {
                    if (JSON.stringify(read()) !== JSON.stringify(req))
                      throw Error("请重新预览影响范围");
                    await projectAPI("/projects/catalog/knowledge/apply", {
                      ...req,
                      confirmation: r.confirmation,
                    });
                    await refresh();
                    $("alert").textContent =
                      req.action === "withdraw"
                        ? "资料已撤回"
                        : "资料已发布为 K" + (d.revision + 1);
                  }),
                true,
              ),
            );
          }),
        ),
        preview,
      );
    }
    select.onchange = draw;
    draw();
  }
  return root;
}

function valuePanel(label) {
  const el = item("details", ""),
    body = item("div", "");
  el.id = "valuePanel";
  el.append(item("summary", "成本与回报 · 估算净节省"), body);
  el.ontoggle = () => {
    if (el.open)
      run(async () => {
        const d = await projectAPI("/projects/catalog/trial");
        const grid = item("div", ""),
          result = item("output", ""),
          fields = {};
        grid.className = "numbers";
        body.replaceChildren(
          item(
            "p",
            `当前配置累计交付 ${d.done} 单，其中 ${d.rework} 单要求修改。已定价推理合计 ¥${d.priced}，另有 ${d.unknown} 次未定价。`,
          ),
        );
        if (!d.done) {
          body.append(item("p", "交付首条短片后可测算回报。"));
          return;
        }
        const names = {
          before: "原流程每单人工（分钟）",
          after: "现流程每单人工（分钟）",
          wage: "人工时薪（元）",
          redo: "每单修改用时（分钟）",
          equipment: "累计设备及其他费用（元）",
        };
        if (d.unknown) names.unpriced = "未定价推理总费用（元）";
        for (const [k, name] of Object.entries(names)) {
          const input = item("input", "");
          input.type = "number";
          input.min = 0;
          input.max =
            k === "equipment" || k === "unpriced" ? 100000000 : 100000;
          input.step = "any";
          input.required = true;
          input.name = k;
          fields[k] = input;
          grid.append(label(name, input));
        }
        grid.oninput = () => result.replaceChildren();
        body.append(
          item(
            "small",
            "现流程人工不含返工，每条修改反馈按一次返工估算。输入仅用于本次计算。",
          ),
          grid,
          button(
            "计算净节省",
            () => {
              const payload = {};
              for (const [k, input] of Object.entries(fields)) {
                if (!input.reportValidity()) return;
                payload[k] = input.valueAsNumber;
              }
              run(async () => {
                const x = await projectAPI(
                  "/projects/catalog/estimate",
                  payload,
                );
                result.replaceChildren(
                  item(
                    "strong",
                    `${Number(x.net) < 0 ? "预计多支出" : "预计净节省"} ¥${x.net.replace(/^-/, "")} · ${x.roi === null ? "投入为零，回报率不可算" : "回报率 " + x.roi + "%"}`,
                  ),
                  item(
                    "p",
                    `按 ${x.done} 单交付、${x.rework_count} 单修改估算，原人工 ¥${x.baseline}，现总成本 ¥${x.total}。`,
                  ),
                  item(
                    "small",
                    `现人工 ¥${x.labor} · 返工 ¥${x.rework} · 推理 ¥${x.models} · 设备及其他 ¥${x.equipment}`,
                  ),
                );
              });
            },
            true,
          ),
          result,
        );
      });
  };
  return el;
}

function trialPanel(label) {
  const el = item("details", ""),
    body = item("div", "");
  el.id = "trialPanel";
  el.append(item("summary", "用途追问 · 小范围试验"), body);
  const load = async (payload) => {
    const d = await projectAPI("/projects/catalog/trial", payload);
    const reason = {
      source: "收到资料问题反馈，已自动停止",
      copy: "收到文案问题反馈，已自动停止",
      manual: "已手动停止",
      default: "当前使用原策略",
    };
    body.replaceChildren(
      item(
        "h3",
        d.percent ? `试验进行中 · 候选策略占 ${d.percent}%` : reason[d.reason],
      ),
    );
    if (d.experiment) {
      body.append(
        item(
          "small",
          `第 ${(d.experiment + 1) / 2} 轮 · 按模型请求随机分组，交付含追问后完成的任务。样本少时请勿据此扩大比例。`,
        ),
      );
      for (const [arm, name] of [
        ["control", "原策略"],
        ["candidate", "候选策略"],
      ]) {
        const a = d.arms[arm];
        body.append(
          item(
            "p",
            `${name}　${a.total} 次请求 · 追问 ${a.asked} · 交付 ${a.done} · 要求修改 ${a.issues}`,
          ),
        );
      }
      body.append(
        item(
          "p",
          `候选策略有 ${d.arms.candidate.relaxed} 次因用途线索一致而跳过追问。`,
        ),
      );
    }
    if (!d.eligible)
      body.append(item("p", "当前模板未通过试验配置检查，使用原策略。"));
    if (d.eligible || d.percent) {
      body.append(
        item(
          "p",
          "仅当用途线索唯一且与模型一致，才允许跳过分差过小引起的追问。此类交付收到文案或资料问题反馈时，系统自动停止本轮试验。",
        ),
      );
      const select = item("select", "");
      if (!d.percent) {
        for (const n of [5, 10, 20]) select.add(new Option(n + "%", n));
        body.append(label("候选策略请求比例", select));
      }
      body.append(
        button(
          d.percent ? "停止并恢复原策略" : "开始小范围试验",
          () =>
            run(() =>
              load({
                expected: d.seq,
                percent: d.percent ? 0 : Number(select.value),
              }),
            ),
          true,
        ),
      );
    }
    body.append(button("刷新对照结果", () => run(() => load())));
  };
  el.ontoggle = () => {
    if (el.open) run(() => load());
  };
  return el;
}

function modelMonitor() {
  const root = item("details", ""),
    body = item("div", "");
  root.id = "modelMonitor";
  root.append(item("summary", "模型复核 · 服务与业务结果"), body);
  const ms = (n) => (n == null ? "暂无数据" : n + " ms");
  async function load() {
    const d = await projectAPI("/projects/catalog/model-reviews");
    const ok = d.states.ready || 0,
      grid = item("div", "");
    grid.className = "numbers";
    body.replaceChildren(item("h3", `本项目最近 ${d.total} 次复核`));
    for (const [name, value] of [
      ["完整返回", ok],
      ["需人工补核", d.total - ok],
      ["完整推理 P95", ms(d.p95_ms)],
      ["模型已加载 P95", ms(d.warm_p95_ms)],
    ]) {
      const entry = item("div", "");
      entry.append(item("small", name), item("strong", String(value)));
      grid.append(entry);
    }
    const states = {
      queue_timeout: "排队超时",
      busy: "繁忙",
      disabled: "未配置",
      timeout: "超时",
      partial: "部分完成",
      unavailable: "服务异常",
    };
    body.append(
      grid,
      item(
        "p",
        Object.entries(states)
          .map(([k, v]) => v + " " + (d.states[k] || 0))
          .join(" · "),
      ),
      item(
        "p",
        `可能冲突 ${d.conflicts} 次 · 配图待复核 ${d.image_reviews} 次 · 主体错配 ${d.mismatches} 镜`,
      ),
      item(
        "small",
        "同一任务多次复核分别统计。业务提示含部分完成的结果，需人工确认。",
      ),
    );
    if (ok) {
      body.append(
        item(
          "p",
          `完整复核 ${d.jobs} 单 · 后续可用 ${d.feedback.accepted || 0} · 要求修改 ${d.feedback.rework || 0} · 暂无评价 ${d.feedback.pending || 0} · 复核前已评价 ${d.feedback.prior || 0}`,
        ),
        item("small", "按任务去重，使用窗口内第一次完整复核作为分界。"),
        item(
          "p",
          `阶段 P95　原文 ${ms(d.stages.nli)} · 配图 ${ms(d.stages.registration)} · 镜头 ${ms(d.stages.captions)}`,
        ),
        item(
          "p",
          `冷启动 ${d.cold} 次 · 进程 CPU 累计 ${d.cpu_ms} ms · 进程峰值 ${d.peak_mib} MiB`,
        ),
        item(
          "small",
          "耗时仅统计完整返回的请求。峰值为共享推理进程生命周期内的内存高点。小样本不代表长期性能。",
        ),
      );
    }
    const q = d.pool;
    body.append(
      item(
        "p",
        `共享推理进程 ${q.active}/${q.workers} 忙碌 · 等待 ${q.queued}/${q.capacity} · 本项目排队 P95 ${ms(d.queue_p95_ms)}`,
      ),
    );
    const path = "/projects/catalog/corrections";
    const pending = await projectAPI(path);
    const labels = {
      entailment: "原文支持",
      neutral: "证据不足",
      contradiction: "可能冲突",
    };
    body.append(
      item("h3", `待审核纠错 · ${pending.length} 条`),
      item(
        "small",
        "请核对判断和使用授权。每条只分配一次，批准后可导出，不会自动训练。",
      ),
    );
    for (const x of pending) {
      const section = item("section", ""),
        actions = item("div", "");
      actions.className = "row";
      section.append(
        item("p", "原文　" + x.premise),
        item("p", "补充　" + x.claim),
        item(
          "p",
          `模型判断为「${labels[x.predicted]}」，员工建议改为「${labels[x.label]}」`,
        ),
        actions,
      );
      for (const [use, title] of [
        ["evaluation", "纳入评测"],
        ["train", "纳入训练"],
        ["rejected", "驳回"],
      ]) {
        actions.append(
          button(title, () =>
            run(async () => {
              await projectAPI(path + "/" + x.id, { use });
              await load();
              body.append(item("p", "已处理 · " + title));
            }),
          ),
        );
      }
      body.append(section);
    }
    const info = item("p", ""),
      downloads = item("div", "");
    downloads.className = "row";
    for (const [use, title] of [
      ["evaluation", "评测"],
      ["train", "训练"],
    ]) {
      downloads.append(
        button("导出" + title + "集", () =>
          run(async () => {
            const rows = await projectAPI(path + "?use=" + use);
            if (!rows.length) {
              info.textContent = "暂无获批的" + title + "样本。";
              return;
            }
            const link = item("a", "");
            link.download = use + ".jsonl";
            link.href = URL.createObjectURL(
              new Blob([rows.map((x) => JSON.stringify(x)).join("\n") + "\n"], {
                type: "application/x-ndjson",
              }),
            );
            link.click();
            setTimeout(() => URL.revokeObjectURL(link.href), 30000);
            info.textContent =
              "已生成 " + rows.length + " 条" + title + "样本。";
          }),
        ),
      );
    }
    body.append(downloads, info, await reviewLearning(d, load));
    body.append(
      item("p", ""),
      button("刷新复核数据", () => run(load)),
    );
  }
  root.ontoggle = () => {
    if (root.open) run(load);
  };
  return root;
}
async function reviewLearning(d, load) {
  const apiPath = "/projects/catalog/alert-model";
  const state = await projectAPI(apiPath);
  const panel = item("section", ""),
    controls = item("div", "");
  panel.id = "reviewLearning";
  controls.className = "row";
  const rate = d.rated
    ? (((d.feedback.rework || 0) * 100) / d.rated).toFixed(1) + "%"
    : "暂无评价";
  panel.append(
    item("h3", "人工复核与返工"),
    item(
      "p",
      `建议核对 ${d.manual_jobs} 单 · 后续评价 ${d.rated} 单 · 要求修改占比 ${rate}`,
    ),
  );
  const cost = item("output", ""),
    fields = item("div", "");
  fields.className = "row";
  function field(name) {
    const label = item("label", name),
      input = item("input", "");
    input.type = "number";
    input.min = "0";
    input.max = "10000";
    input.step = "any";
    input.style.width = "7em";
    label.append(input);
    fields.append(label);
    input.oninput = estimate;
    return input;
  }
  const minutes = field("每单分钟 "),
    wage = field("时薪（元） ");
  function estimate() {
    const m = minutes.valueAsNumber,
      w = wage.valueAsNumber;
    cost.textContent =
      Number.isFinite(m + w) && minutes.validity.valid && wage.validity.valid
        ? `估算复核成本 ¥${((d.manual_jobs * m * w) / 60).toFixed(2)}`
        : "填写两项估算人工成本";
  }
  estimate();
  panel.append(
    fields,
    item("p", ""),
    cost,
    item(
      "p",
      "按窗口内需核对的任务去重，每单按一次估算。修改占比仅统计完整复核后收到评价的任务。",
    ),
  );
  const title = state.stale
    ? "样本已变化，已停用"
    : state.percent
      ? `灰度 ${state.percent}%`
      : state.report?.reasons.length
        ? "暂缓发布"
        : state.report
          ? "可灰度"
          : "未训练";
  panel.append(
    item(
      "h3",
      `冲突提醒 · ${state.version ? "v" + state.version + " · " : ""}${title}`,
    ),
    item("p", `获批训练 ${state.train} 条 · 项目评测 ${state.evaluation} 条`),
  );
  const report = state.report;
  if (report) {
    for (const [name, x] of [
      ["跨行业", report.public],
      ["项目", report.local],
    ])
      if (x.total)
        panel.append(
          item(
            "p",
            `${name} ${x.total} 条 · 漏报 ${x.missed} → ${x.missed - x.recovered} · 误报 ${x.false_alarms} → ${x.false_alarms + x.extra}`,
          ),
        );
    for (const reason of report.reasons) {
      const msg = item("p", reason);
      msg.style.color = "#ffce95";
      panel.append(msg);
    }
  }
  function action(text, action, percent = 0) {
    controls.append(
      button(text, () =>
        run(async () => {
          await projectAPI(apiPath, { expected: state.seq, action, percent });
          await load();
          document
            .getElementById("reviewLearning")
            ?.scrollIntoView({ block: "nearest" });
        }),
      ),
    );
  }
  if (state.percent) action("回滚至基础模型", "rollback");
  else if (report && !report.reasons.length)
    for (const n of state.options) action("灰度 " + n + "%", "canary", n);
  else if (!report && state.train) action("训练并评测", "train");
  panel.append(
    controls,
    item(
      "small",
      "用公开样本和获批纠错训练辅助分类器。仅增加人工提醒，不替代审批。训练与评测须用不同原文。",
    ),
  );
  if (state.history.length) {
    const details = item("details", "");
    details.append(item("summary", "版本与灰度记录"));
    for (const h of state.history) {
      const t = d.trials[h.seq];
      details.append(
        item(
          "p",
          `#${h.seq} · v${h.version} · ${h.action === "train" ? "训练" : h.action === "rollback" ? "回滚" : "灰度 " + h.percent + "%"}` +
            (t
              ? ` · 试用 ${t.assigned} 次 / 对照 ${t.control} 次 / 提醒 ${t.flags} 次`
              : ""),
        ),
      );
    }
    panel.append(details);
  }
  const compare = item("a", "用公开错题比较不同方案的复核成本 ↗");
  compare.href = "/review-cost";
  compare.target = "_blank";
  compare.rel = "noopener noreferrer";
  compare.style.color = "#b4edd5";
  panel.append(item("p", ""), compare);
  return panel;
}
