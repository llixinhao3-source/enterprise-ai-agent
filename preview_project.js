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
      await submit();
    }),
  );
  async function submit(retry_of = "") {
    const text = field.value;
    try {
      const task = await projectAPI("/projects/plan", {
        text,
        token,
        assistant: currentAssistant.value,
        retry_of,
      });
      await displayProject(task);
    } catch (error) {
      if (!error.purpose) throw error;
      const prompt = item("section", "");
      prompt.id = "confirmPurpose";
      prompt.append(
        item("h3", "这条短片用来做什么？"),
        item("p", "还不能确定用途。选好后再核对方案，当前没有开始制作。"),
      );
      for (const choice of error.purpose.choices)
        prompt.append(
          button(choice.title, () =>
            run(async () => {
              if (field.value !== text) throw Error("需求已经修改，请重新提交");
              const revised = text + "，用途为" + choice.term;
              if (revised.length > 240) throw Error("请缩短需求并注明用途");
              field.value = lastText = revised;
              token = crypto.randomUUID();
              prompt.remove();
              await submit(error.purpose.request_id);
            }),
          ),
        );
      prompt.append(
        button("放弃本次制作", () =>
          run(async () => {
            await projectAPI(
              "/projects/clarifications/" +
                error.purpose.request_id +
                "/abandon",
              {},
            );
            box.replaceChildren(item("p", "已放弃本次制作，需求文字已保留。"));
            token = lastText = "";
          }),
        ),
      );
      box.replaceChildren(prompt);
    }
  }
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
        if (row.status === "outdated") line.querySelector("button")?.remove();
        box.append(line);
      }
    }),
  );
  jobs.id = "projectJobs";
  const states = {
    outdated: "旧资料已失效，请重新提交",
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
 #deliveryReview,#modelMonitor{border-top:1px solid #43616b;padding:16px 0;margin-top:14px;font-variant-numeric:tabular-nums}
 #modelMonitor section{overflow-wrap:anywhere;border-top:1px solid #43616b;padding:12px 0}
 #correction{margin:16px 0}
 #deliveryReview label{display:grid;gap:6px;max-width:680px;margin:16px 0}
 #deliveryReview :is(input,select){min-width:0;width:100%}
 #deliveryReview output{display:block;max-width:680px;overflow-wrap:anywhere}
 #deliveryReview h3,#modelMonitor h3{margin:18px 0 10px}
 #deliveryReview p,#modelMonitor p{margin:10px 0;line-height:1.65}
 #deliveryReview .notice{color:#ffce95}
 #modelMonitor strong{font-size:22px;color:#b4edd5;display:block}
 #modelMonitor .numbers{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:14px;margin:16px 0}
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
    if (p.branch === "review" && p.tools.includes("render"))
      status.before(item("small", "此用途需人工审批"));
    if (p.checks?.length) {
      const note = p.checks.filter((c) => c.review).map((c) => c.reason);
      if (p.checks.some((c) => c.name === "evidence"))
        note.unshift("已核对必需资料");
      if (note.length) status.before(item("p", note.join(" · ")));
    }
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
      if (done.plan.evidence) box.append(deliveryReview(done, path));
      const feedback = item("section", "");
      feedback.id = "deliveryFeedback";
      feedback.append(item("h3", "成片符合需求吗？"));
      const names = {
        accepted: "可以使用",
        copy: "脚本",
        source: "引用",
        image: "图片",
        video: "视频",
      };
      if (done.feedback) {
        const f = done.feedback;
        feedback.append(
          item("p", names[f.category] + " · " + (f.note || "已确认")),
        );
        if (f.category !== "accepted")
          feedback.append(
            item(
              "strong",
              f.resolution
                ? "处理记录 · " + f.resolution
                : "已提交，等待项目管理员处理",
            ),
          );
      } else {
        const category = item("select", ""),
          note = item("textarea", "");
        category.setAttribute("aria-label", "交付评价");
        for (const [k, v] of Object.entries(names))
          category.add(new Option(k === "accepted" ? v : v + "需要调整", k));
        note.placeholder = "说明需要调整的地方";
        note.maxLength = 250;
        note.hidden = true;
        note.setAttribute("aria-label", "修改意见");
        category.onchange = () => {
          note.hidden = category.value === "accepted";
        };
        feedback.append(
          category,
          note,
          button("提交评价", () =>
            run(async () => {
              if (!note.hidden && !note.value.trim())
                throw Error("请填写修改意见");
              const updated = await projectAPI(path + "/feedback", {
                category: category.value,
                note: note.hidden ? "" : note.value.trim(),
              });
              await finish(updated);
            }),
          ),
        );
      }
      box.append(feedback);
      if (done.media?.length) {
        const variants = item("details", "");
        variants.id = "projectDrafts";
        variants.append(
          item("summary", "制作候选稿"),
          item("p", "仅供内部复核，原片保留。候选稿不会自动发布。"),
        );
        const labels = {
          color: "调色对照图",
          cover: "神经网络背景封面",
          motion: "动态背景短片",
          export: "视频重新封装",
          generate: "图生视频",
        };
        for (const kind of done.media) {
          const target = path + "/draft/" + kind;
          const group = item("div", "");
          group.className = "row";
          const ready = done.drafts.includes(kind);
          const make = button((ready ? "查看" : "制作") + labels[kind], () =>
            run(async () => {
              make.textContent = "正在取回…";
              try {
                if (!ready) await projectAPI(target, {});
                const url = await media(target);
                if (stamp !== epoch) return;
                const sample = item(
                  ["cover", "color"].includes(kind) ? "img" : "video",
                  "",
                );
                if (!["cover", "color"].includes(kind)) sample.controls = true;
                else sample.alt = labels[kind];
                sample.src = url;
                sample.style.cssText =
                  "width:min(100%,300px);max-height:380px;object-fit:contain";
                const link = item("a", "保存" + labels[kind]);
                link.href = url;
                link.download =
                  kind + (["cover", "color"].includes(kind) ? ".png" : ".mp4");
                group.replaceChildren(sample, link);
              } finally {
                make.textContent = "查看或制作" + labels[kind];
              }
            }),
          );
          group.append(make);
          variants.append(group);
        }
        box.append(variants);
      }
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

// All project configuration is scoped to the currently selected project.
function templatePanel(label, refresh) {
  const area = item("details", ""),
    editor = item("div", "");
  area.id = "projectConfig";
  area.append(item("summary", "短片模板 · 编辑、试跑与恢复"), editor);
  area.ontoggle = () => {
    if (area.open) run(load);
  };
  async function load() {
    const { current, items, draft, docs } = await projectAPI(
      "/projects/config/history",
    );
    const versions = item("select", ""),
      purpose = item("select", ""),
      form = item("div", ""),
      test = item("div", "");
    test.id = "templateTrial";
    test.setAttribute("aria-live", "polite");
    for (const r of items)
      versions.add(
        new Option(
          "T" +
            r.revision +
            (r.revision === current.revision ? " · 当前模板" : " · 历史模板"),
          r.revision,
        ),
      );
    if (draft && draft.expected === current.expected)
      versions.add(new Option("最近试跑的草稿", "draft"));
    let templates;
    function chooseVersion() {
      templates = structuredClone(
        versions.value === "draft"
          ? draft.templates
          : items.find((r) => r.revision === Number(versions.value)).templates,
      );
      purpose.replaceChildren();
      for (const [key, t] of Object.entries(templates))
        purpose.add(new Option(t.title, key));
      change();
    }
    function change() {
      test.replaceChildren();
      const t = templates[purpose.value],
        title = item("input", ""),
        terms = item("input", ""),
        points = item("input", "");
      title.maxLength = 32;
      title.value = t.title;
      terms.value = t.terms.join("、");
      points.type = "number";
      points.min = 0;
      points.max = 1000;
      points.value = t.points;
      const sources = docs.filter((d) => t.sources.includes(d.id));
      const fields = t.script.map(([id, n], i) => {
        const field = item("select", "");
        for (const doc of sources)
          doc.lines.forEach((line, j) =>
            field.add(
              new Option(
                doc.source + " · " + line,
                JSON.stringify([doc.id, j]),
              ),
            ),
          );
        field.value = JSON.stringify([id, n]);
        return field;
      });
      const action = button("保存并试跑模板", () =>
        run(async () => {
          test.replaceChildren();
          if (!points.value || !title.value.trim())
            throw Error("请填写用途和点数");
          const selected = {
            ...t,
            title: title.value.trim(),
            points: Number(points.value),
            terms: terms.value.split(/[、，,]/).map((x) => x.trim()),
            script: fields.map((c) => JSON.parse(c.value)),
          };
          const result = await projectAPI("/projects/config/test", {
            expected: current.expected,
            templates: { ...templates, [purpose.value]: selected },
          });
          test.append(item("strong", "引用核对通过 · 尚未发布"));
          for (const r of result.results)
            test.append(
              item("p", r.title + " · " + r.points + " 点"),
              item("small", r.lines.join(" / ")),
            );
          test.append(
            item(
              "p",
              "发布整套模板将清除项目草稿。已确认任务保留原方案，未确认的需重提。自动选模需要重新评测。",
            ),
            button(
              "发布为 T" + (current.revision + 1),
              () =>
                run(async () => {
                  await projectAPI("/projects/config/publish/" + result.id, {});
                  await refresh();
                  $("alert").textContent =
                    "模板已发布为 T" + (current.revision + 1);
                }),
              true,
            ),
          );
        }),
      );
      form.replaceChildren(
        label("用途名称", title),
        label("识别词，顿号分隔", terms),
        label("模拟点数", points),
        ...fields.map((c, i) => label("第 " + (i + 1) + " 段依据", c)),
        item("small", "本次只编辑一个用途。切换用途会重置未保存的输入。"),
        action,
      );
      form.oninput = () => test.replaceChildren();
    }
    versions.onchange = chooseVersion;
    purpose.onchange = change;
    chooseVersion();
    editor.replaceChildren(
      label("载入模板版本", versions),
      label("选择用途", purpose),
      form,
      test,
    );
  }
  return area;
}

function deliveryReview(done, path) {
  const root = item("details", ""),
    source = item("select", ""),
    claim = item("input", ""),
    result = item("output", "");
  root.id = "deliveryReview";
  const field = (title, input) => {
    const label = item("label", title);
    label.append(input);
    return label;
  };
  done.plan.lines.forEach((line, i) =>
    source.add(new Option(`第 ${i + 1} 句 · ${line}`, i + 1)),
  );
  claim.placeholder = "输入一句待核实的补充文案";
  claim.maxLength = 160;
  claim.required = true;
  source.onchange = claim.oninput = () => result.replaceChildren();
  const submit = button(
    "开始复核",
    async () => {
      if (!claim.value.trim()) {
        result.textContent = "请先填写待核实的说法。";
        claim.focus();
        return;
      }
      submit.disabled = source.disabled = claim.disabled = true;
      result.textContent =
        "正在核对原文、配图和三个镜头。首次加载模型可能需要一两分钟。";
      try {
        const d = await projectAPI(path + "/model-review", {
          line: Number(source.value),
          claim: claim.value.trim(),
        });
        const states = {
          queue_timeout: "等待超时，请稍后重试",
          busy: "服务正忙，稍后可重试",
          timeout: "复核超时，请重试",
          unavailable: "复核服务暂不可用",
          disabled: "未配置本地复核模型",
          partial: "部分检查未完成",
        };
        result.replaceChildren();
        if (states[d.state])
          result.append(
            item("p", states[d.state] + "。未完成的部分请人工核对。"),
          );
        if (!["ready", "partial"].includes(d.state)) return;
        const relation = {
          entailment: "原文支持",
          neutral: "证据不足",
          contradiction: "可能冲突",
        };
        const header = item(
          "h3",
          d.nli ? relation[d.nli.predicted] : "原文未核验",
        );
        if (d.nli?.predicted !== "entailment") header.className = "notice";
        result.append(header);
        if (d.alert?.flag) {
          const warning = item(
            "p",
            "辅助模型发现潜在冲突，请核对适用对象、条件和数量后再使用。",
          );
          warning.className = "notice";
          result.append(warning);
        }
        if (d.nli)
          result.append(
            item(
              "p",
              {
                entailment: "模型认为选中的原文支持这句话，请确认适用条件。",
                neutral: "这句原文不足以证明补充说法，请另查依据。",
                contradiction: "补充说法与所选原文可能相反，请核清后再使用。",
              }[d.nli.predicted],
            ),
          );
        if (d.review_id) {
          const box = item("details", ""),
            choice = item("select", "");
          box.id = "correction";
          choice.add(new Option("请选择判断", ""));
          for (const [key, name] of Object.entries(relation))
            if (key !== d.nli.predicted) choice.add(new Option(name, key));
          const send = button("同意保存并提交", () =>
            run(async () => {
              await projectAPI(path + "/corrections", {
                review_id: d.review_id,
                line: Number(source.value),
                claim: claim.value.trim(),
                label: choice.value,
              });
              box.replaceChildren(item("summary", "已提交，等待管理员审核"));
              box.open = false;
            }),
          );
          send.disabled = true;
          choice.onchange = () => (send.disabled = !choice.value);
          box.append(
            item("summary", "判断有误？提交纠错"),
            field("你的判断", choice),
            item(
              "p",
              "提交会保存原文和补充文案，项目管理员审核后可用于训练或评测。请勿提交敏感信息。",
            ),
            send,
          );
          result.append(box);
        }
        const image = d.registration;
        result.append(
          item(
            "p",
            "配图　" +
              (!image
                ? "未核验"
                : image.state === "manual_review"
                  ? "无法可靠对齐，请查看原图"
                  : `重叠区域 ${(image.coverage * 100).toFixed(1)}%，${image.count} 处疑点`),
          ),
        );
        const labels = {
          subject_match: "主体一致",
          review_copy: "文案需查证",
          mismatch: "主体错配",
          review_image: "画面待核对",
        };
        if (d.captions)
          for (const x of d.captions.shots)
            result.append(
              item(
                "p",
                `镜头 ${x.shot}　${done.plan.lines[x.shot - 1]} · ${labels[x.status]}`,
              ),
            );
        else result.append(item("p", "镜头未核验"));
        result.append(
          item(
            "small",
            "仅检查主体，成分、价格及功效仍需另查依据。复核不会改写成片或更改审批。",
          ),
        );
      } catch (e) {
        result.textContent = e.message + "。请刷新后核对任务状态。";
      } finally {
        submit.disabled = source.disabled = claim.disabled = false;
      }
    },
    true,
  );
  root.append(
    item("summary", "核对补充文案与成片"),
    field("选择引用原文", source),
    field("待核实的说法", claim),
    submit,
    result,
  );
  return root;
}
