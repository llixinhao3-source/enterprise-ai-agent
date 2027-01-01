// Reuse the employee form, login and the desk's request lock.
(() => {
  const field = $("requestText"),
    box = $("proposal");
  const start = button("制作项目短片", () =>
    run(async () => {
      if (!field.value.trim())
        field.value = (
          await projectAPI("/projects/options/current/brief")
        ).brief;
      resetPreview();
      if (lastText !== field.value) {
        token = crypto.randomUUID();
        lastText = field.value;
      }
      const task = await projectAPI("/projects/plan", {
        text: field.value,
        token,
        assistant: currentAssistant.value,
      });
      await displayProject(task);
    }),
  );
  start.id = "projectStart";
  const jobs = button("我的短片", () =>
    run(async () => {
      const rows = await projectAPI("/projects/tasks/recent");
      cleanup();
      resetPreview();
      box.append(item("h3", "我的短片 · 最近 20 条"));
      if (!rows.length) box.append(item("p", "还没有短片任务。"));
      for (const row of rows) {
        const line = item("div", "");
        line.className = "row";
        line.append(
          item(
            "span",
            row.title + " · " + row.id.slice(0, 6) + " · " + states[row.status],
          ),
          button("查看", () =>
            run(async () => {
              const current = await projectAPI("/projects/" + row.id);
              cleanup();
              resetPreview();
              field.value = current.plan.text;
              await displayProject(current);
            }),
          ),
        );
        box.append(line);
      }
    }),
  );
  jobs.id = "projectJobs";
  const states = {
    pending: "待确认",
    review: "待审批",
    rejected: "已退回",
    queued: "排队中",
    running: "正在制作",
    done: "已交付",
    failed: "制作中断",
    rework: "待返工",
  };
  $("staffExample").after(start, jobs);
  let epoch = 0;
  let token = "",
    lastText = "",
    urls = [];
  function cleanup() {
    epoch++;
    urls.forEach((u) => URL.revokeObjectURL(u));
    urls = [];
    start.hidden = false;
  }
  field.addEventListener("input", () => {
    cleanup();
    token = lastText = "";
  });
  $("login").addEventListener("submit", () => {
    cleanup();
    token = lastText = "";
  });
  const css = item(
    "style",
    `
 #projectReview{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:24px;margin:20px 0}
 #projectReview img{width:100%;display:block;border-radius:12px;margin:0 0 10px}
 #projectReview ol{padding:0;list-style:none;margin:0 0 18px}
 #projectReview li{padding:9px 0;border-bottom:1px solid #36505c;display:flex;align-items:center;gap:18px}
 #projectReview h3{margin:0 0 8px}
 #projectReview p{margin:6px 0;overflow-wrap:anywhere}
 #proposal video{display:block;width:min(100%,320px);margin:16px auto}
 @media(max-width:650px){#projectReview{grid-template-columns:1fr;gap:12px}}
 `,
  );
  document.head.append(css);
  async function media(path) {
    const res = await fetch(path, {
      headers: { ...projectHeaders(), Authorization: "Bearer " + key },
    });
    if (!res.ok) throw Error("素材不可用，请核对授权后重新提交");
    const url = URL.createObjectURL(await res.blob());
    urls.push(url);
    return url;
  }
  async function displayProject(task) {
    const stamp = ++epoch;
    const path = "/projects/" + task.id,
      p = task.plan;
    const photo = item("img", "");
    photo.alt = "本次短片使用的商品照片";
    photo.src = await media(path + "/file/image");
    start.hidden = $("previewRequest").hidden = true;
    const grid = item("div", ""),
      left = item("div", ""),
      right = item("div", ""),
      list = item("ol", "");
    grid.id = "projectReview";
    left.append(
      photo,
      item("small", p.license),
      item(
        "p",
        p.check.state === "no_alert"
          ? "质检未报警，请核对图片细节"
          : p.check.state === "blur"
            ? "图片可能模糊，请更换清晰原图后重新提交"
            : "发现差异，请返工后重新提交",
      ),
    );
    if (p.check.focus != null)
      left.append(
        item(
          "small",
          "清晰度 " + p.check.focus + " · 项目最低 " + p.check.minimum,
        ),
      );
    if (!p.lines.length) right.append(item("p", "质检已停止，未生成脚本。"));
    p.lines.forEach((line, i) => {
      const li = item("li", "");
      li.append(
        item("small", i * 5 + "–" + (i + 1) * 5 + " 秒"),
        item("strong", line),
      );
      list.append(li);
    });
    if (p.lines.length)
      right.append(item("h3", "分镜脚本"), list, item("h3", "引用依据"));
    for (const r of p.refs)
      right.append(
        item(
          "small",
          r.source +
            (r.engine === "bge-zh" ? " · 语义重排第 " + r.rank + " 位" : ""),
        ),
        item("p", r.quote),
      );
    grid.append(left, right);
    const status = item("p", "15 秒 · 无声预览 · " + p.points + " 模拟点数");
    box.replaceChildren(
      item(
        "h3",
        p.title +
          " · " +
          (p.routing?.via === "model"
            ? "模型建议，请确认用途"
            : "按业务规则匹配"),
      ),
      grid,
      status,
    );
    const diagram = item("div", "");
    grid.before(diagram);
    projectGraph(diagram, [
      ...(p.stages || ["search", "inspect"]).map(
        (k) => ({ search: "检索", inspect: "图片比对", focus: "清晰度" })[k],
      ),
      ...(task.status === "rework"
        ? ["返工"]
        : !p.tools?.includes("render")
          ? ["仅审稿"]
          : [
              "确认",
              ...(p.review ? ["审批"] : []),
              p.transitions ? "淡入淡出交付" : "交付",
            ]),
    ]);
    if (task.status === "rejected") {
      status.textContent = "已退回 · " + task.decision.note;
      return;
    }
    if (task.status === "review") {
      status.textContent = "已送审，可从我的短片查看进度。";
      return;
    }
    if (!p.tools?.includes("render") && p.tools) {
      status.textContent = "仅审稿 · 当前助手不能制作成片";
      return;
    }
    if (task.status === "rework") return;
    const action = button(
      task.status === "failed"
        ? "重试制作"
        : p.review
          ? "确认并提交审批"
          : "确认并制作预览",
      () =>
        run(async () => {
          action.disabled = true;
          try {
            if (task.background || p.review) {
              const queued = await projectAPI(path + "/queue", {});
              follow(queued);
            } else {
              status.textContent = "正在制作预览…";
              await projectAPI(path + "/confirm", {});
              await finish(await projectAPI(path + "/execute", {}));
            }
          } finally {
            action.disabled = false;
          }
        }),
      true,
    );
    box.append(action);
    async function finish(done) {
      const video = item("video", "");
      video.controls = video.playsInline = true;
      video.src = await media(path + "/file/video");
      if (stamp !== epoch) return;
      status.textContent =
        p.title +
        " · 已交付 · " +
        done.receipt.seconds +
        " 秒 · " +
        done.receipt.points +
        " 模拟点数";
      const save = item("a", "保存 MP4");
      save.href = video.src;
      save.download = "preview.mp4";
      const info = item("details", "");
      const route = p.routing || {},
        usage = route.usage?.[0];
      info.append(
        item("summary", "交付记录"),
        item(
          "p",
          done.id +
            " · 渲染 " +
            done.receipt.render_ms +
            " 毫秒 · 第 " +
            done.receipt.attempt +
            " 次执行",
        ),
        item(
          "p",
          usage
            ? usage.model +
                " · " +
                (usage.input ?? "未知") +
                " 输入 / " +
                (usage.output ?? "未知") +
                " 输出 token · " +
                (route.estimated_cny == null
                  ? "未定价"
                  : "估算 ¥" + route.estimated_cny)
            : "规则路径 · 无模型调用",
        ),
        item("p", done.receipt.sha256),
      );
      info.style.overflowWrap = "anywhere";
      box.replaceChildren(status, video, save, info);
    }
    async function follow(current) {
      if (stamp !== epoch) return;
      try {
        if (current.status === "review") {
          action.hidden = true;
          status.textContent = "已送审，可从我的短片查看进度。";
          return;
        }
        if (current.status === "done") {
          await finish(current);
          return;
        }
        if (current.status === "failed" && !current.scheduled) {
          status.textContent =
            "未能生成预览，未计交付点数。请检查素材或服务后重试。";
          action.hidden = false;
          action.textContent = "重试制作";
          return;
        }
        action.hidden = true;
        status.textContent =
          (current.status === "failed"
            ? "正在等待自动重试"
            : states[current.status]) +
          " · 可离开页面，稍后从「我的短片」查看。";
        setTimeout(async () => {
          if (stamp !== epoch) return;
          try {
            await follow(await projectAPI(path));
          } catch (e) {
            status.textContent = e.message + "。请从我的短片重新查看。";
          }
        }, 1000);
      } catch (e) {
        status.textContent = e.message;
      }
    }
    if (task.status === "done" || task.scheduled || task.status === "running")
      await follow(task);
  }
})();

// Administrative editing stays within the existing department settings.
(() => {
  const area = item("details", ""),
    editor = item("div", "");
  area.id = "projectConfig";
  area.append(item("summary", "短片模板 · 用途与点数"), editor);
  $("agentAdmin").append(area);
  $("login").addEventListener("submit", () => {
    area.open = false;
    editor.replaceChildren();
  });
  area.ontoggle = () => {
    if (area.open) run(load);
  };
  async function load() {
    const cfg = await projectAPI("/projects/config/current");
    const select = item("select", ""),
      title = item("input", ""),
      terms = item("input", ""),
      points = item("input", ""),
      note = item("p", ""),
      approval = item("input", "");
    points.type = "number";
    points.min = 0;
    points.max = 1000;
    title.maxLength = 32;
    approval.type = "checkbox";
    approval.style.width = "auto";
    for (const [id, t] of Object.entries(cfg.templates))
      select.add(new Option(t.title, id));
    function label(name, field) {
      const l = item("label", name);
      l.append(field);
      return l;
    }
    const save = button(
      "发布模板",
      () =>
        run(async () => {
          if (!approval.checked) throw Error("请先核对发布影响");
          const id = select.value;
          const template = {
            ...cfg.templates[id],
            title: title.value.trim(),
            terms: terms.value.split(/[、，,]/).map((s) => s.trim()),
            points: Number(points.value),
          };
          if (
            !template.title ||
            !points.value ||
            template.terms.some((w) => !w)
          )
            throw Error("请补全名称、识别词和点数");
          const result = await projectAPI(
            "/projects/config/current",
            {
              expected: cfg.expected,
              templates: { ...cfg.templates, [id]: template },
            },
            "PUT",
          );
          await load();
          $("alert").textContent = "短片模板已发布 · 版本 " + result.revision;
        }),
      true,
    );
    function change() {
      const t = cfg.templates[select.value];
      title.value = t.title;
      terms.value = t.terms.join("、");
      points.value = t.points;
      approval.checked = false;
      note.textContent =
        "当前版本 " + cfg.revision + " · 引用 " + t.sources.join("、");
    }
    select.onchange = change;
    change();
    editor.replaceChildren(
      label("模板", select),
      note,
      label("用途名称", title),
      label("识别词，顿号分隔", terms),
      label("模拟点数", points),
      label("我已确认发布后本项目旧方案、队列和下载链接将失效", approval),
      save,
    );
  }
})();
