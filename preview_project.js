// Reuse the employee form, login and the desk's request lock.
(() => {
  const field = $("requestText"),
    box = $("proposal");
  const start = button("制作项目短片", () =>
    run(async () => {
      if (!field.value.trim())
        field.value = (await api("/projects/options/current/brief")).brief;
      resetPreview();
      if (lastText !== field.value) {
        token = crypto.randomUUID();
        lastText = field.value;
      }
      const task = await api("/projects/plan", { text: field.value, token });
      await displayProject(task);
    }),
  );
  start.id = "projectStart";
  $("staffExample").after(start);
  let token = "",
    lastText = "",
    urls = [];
  function cleanup() {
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
      headers: { Authorization: "Bearer " + key },
    });
    if (!res.ok) throw Error("素材不可用，请核对授权后重新提交");
    const url = URL.createObjectURL(await res.blob());
    urls.push(url);
    return url;
  }
  async function displayProject(task) {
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
          : "发现差异，请返工后重新提交",
      ),
    );
    p.lines.forEach((line, i) => {
      const li = item("li", "");
      li.append(
        item("small", i * 5 + "–" + (i + 1) * 5 + " 秒"),
        item("strong", line),
      );
      list.append(li);
    });
    right.append(item("h3", "分镜脚本"), list, item("h3", "引用依据"));
    for (const r of p.refs)
      right.append(item("small", r.source), item("p", r.quote));
    grid.append(left, right);
    const status = item("p", "15 秒 · 无声预览 · " + p.points + " 模拟点数");
    box.replaceChildren(grid, status);
    if (task.status === "rework") return;
    const action = button("确认并制作预览", () => run(deliver), true);
    box.append(action);
    async function deliver() {
      status.textContent = "正在核对授权并准备预览…";
      try {
        await api(path + "/confirm", {});
        const done = await api(path + "/execute", {});
        const video = item("video", "");
        video.controls = video.playsInline = true;
        video.src = await media(path + "/file/video");
        status.textContent =
          "已交付 · " +
          done.receipt.seconds +
          " 秒 · " +
          done.receipt.points +
          " 模拟点数";
        const save = item("a", "保存 MP4");
        save.href = video.src;
        save.download = "preview.mp4";
        const info = item("details", "");
        info.append(
          item("summary", "交付记录"),
          item("p", done.id + " · " + done.receipt.render_ms + " ms"),
          item("p", done.receipt.sha256),
        );
        info.style.overflowWrap = "anywhere";
        box.replaceChildren(status, video, save, info);
      } catch (error) {
        status.textContent = error.message;
        action.textContent = "重新核对并重试";
        throw error;
      }
    }
    if (task.status === "done") await deliver();
  }
})();
