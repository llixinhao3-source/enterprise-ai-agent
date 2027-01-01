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
#projectCenter label{min-width:0;max-width:100%;margin:0;display:block}
#projectCenter select{max-width:100%;min-width:0}
#projectCenter section{margin:16px 0 0}
#projectCenter .manager{display:grid;gap:18px;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr))}
#projectCenter .manager>*{min-width:0}
#projectCenter .manager select,#projectCenter .manager input:not([type=checkbox]){width:100%;margin:6px 0 10px}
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
    $("projectConfig").open = false;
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
      const [models, assets] = await Promise.all(
        ["catalog/models", "assets/list"].map((path) =>
          projectAPI("/projects/" + path),
        ),
      );
      const columns = item("div", "");
      columns.className = "manager";
      panel.append(columns);
      const form = item("section", ""),
        registry = item("section", ""),
        library = item("section", "");
      columns.append(form, registry, library);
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
      model.prepend(new Option("仅用规则", ""));
      model.selectedIndex = 0;
      const permit = choices(["允许制作", "仅审稿"]),
        review = choices(["全部审批", "按项目点数分流"]);
      const flow = item("div", "");
      const redraw = () => {
        flow.replaceChildren();
        projectGraph(flow, [
          "检索资料",
          "图片质检",
          "员工确认",
          ...(permit.selectedIndex
            ? ["停止制作"]
            : [
                review.selectedIndex
                  ? "≥ " + info.review_at + " 点需审批"
                  : "人工审批",
                "生成短片",
              ]),
        ]);
      };
      permit.onchange = review.onchange = redraw;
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
        label("执行权限", permit),
        label("审批条件", review),
        flow,
        item("p", "保存会使本项目旧任务和下载失效。同名助手将更新。"),
      );
      const confirm = item("input", "");
      confirm.type = "checkbox";
      confirm.id = "agentImpact";
      form.append(
        label("已核对影响", confirm),
        button(
          "保存项目助手",
          () =>
            run(async () => {
              if (!confirm.checked || !name.value.trim())
                throw Error("请填写名称并核对影响");
              await projectAPI(
                "/projects/catalog/assistant",
                {
                  name: name.value.trim(),
                  expected: info.expected,
                  profiles: [purpose.value],
                  sources: refs.filter((c) => c.checked).map((c) => c.value),
                  tools: permit.selectedIndex
                    ? ["search", "inspect"]
                    : info.tools,
                  model: model.value,
                  review: !review.selectedIndex,
                },
                "PUT",
              );
              await openPanel();
              $("alert").textContent = "项目助手已保存";
            }),
          true,
        ),
      );
      registry.append(
        item("h3", "模型与用量"),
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
      registry.append(item("h3", "已配置助手"));
      for (const [n, a] of Object.entries(info.assistants))
        registry.append(
          item(
            "p",
            n +
              " · " +
              a.profiles.map((k) => info.titles[k] || k).join("、") +
              " · " +
              (a.model || "规则"),
          ),
        );
      library.append(
        item("h3", "项目资产"),
        item("p", assets.license),
        item("small", assets.photo),
        item(
          "p",
          assets.documents.map((d) => d.id + " · " + d.title).join(" / "),
        ),
        item("p", "当前版本成片 " + assets.videos.length + " 条"),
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
