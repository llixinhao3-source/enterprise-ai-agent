const $ = (id) => document.getElementById(id);

const state = desk();
function paint() {
  $("log").textContent = state.log.join("\n");
  $("db").textContent =
    Array.from(
      state.tickets.values(),
      (x) => "#" + x.id + " " + x.team + " · " + x.text,
    ).join("\n") || "暂无记录";
  $("approve").disabled = $("reject").disabled = !state.active;
}
$("plan").onclick = () => {
  state.plan($("q").value);
  paint();
};
$("q").oninput = () => {
  if (state.active) state.finish(false);
  paint();
};
for (const id of ["approve", "reject"])
  $(id).onclick = () => {
    state.finish(id === "approve");
    paint();
  };
$("plan").click();
