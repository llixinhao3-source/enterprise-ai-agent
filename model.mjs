import fs from "node:fs";
import vm from "node:vm";
const core = vm.createContext({});
vm.runInContext(
  fs.readFileSync(new URL("./core.js", import.meta.url), "utf8"),
  core,
);
const q = process.argv[2];
if (!q) throw Error("Missing input");
const desk = core.desk();
const response = await fetch("http://127.0.0.1:11434/api/generate", {
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify({
    model: process.env.MODEL || "qwen2.5:3b",
    stream: false,
    prompt:
      "Return only IT, Facilities or review for this ticket. Use IT for computers or networks and Facilities for air conditioning or lights. Otherwise review." +
      q,
  }),
});
if (!response.ok) throw Error("Local inference failed " + response.status);
const reply = (await response.json()).response;
desk.plan(q, reply.trim());
console.log(desk.log);
