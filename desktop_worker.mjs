// One-shot local preflight. Only stable tool identifiers and units cross the boundary.
const [job, revision, device] = process.argv.slice(2);
const base = new URL(process.env.WORKFLOW_URL || "http://127.0.0.1:8000");
if (base.protocol !== "https:" && !(base.protocol === "http:" && base.hostname === "127.0.0.1")) {
  throw Error("Remote connections require HTTPS");
}
if (![job,revision].every(v => /^[1-9]\d*$/.test(v)) || !device || !process.env.DEVICE_KEY) {
  throw Error("Expected job, revision, device and DEVICE_KEY");
}
const headers = {"Content-Type":"application/json","X-Device-Key":process.env.DEVICE_KEY};
if (process.env.SUBMITTER_KEY) headers.Authorization="Bearer "+process.env.SUBMITTER_KEY;
async function send(action,fields={}) {
  const response=await fetch(new URL("/jobs/"+job+"/worker",base),{
    method:"POST",headers,redirect:"error",signal:AbortSignal.timeout(15000),
    body:JSON.stringify({protocol:"execution/1",revision:Number(revision),device,action,...fields})
  });
  if (!response.ok) throw Error("Worker HTTP "+response.status+" · check original job before retrying");
  return response.json();
}
const packet=await send("claim");
if(packet.protocol!=="execution/1" || packet.device!==device || packet.job!==Number(job) ||
   packet.revision!==Number(revision) || !packet.steps.every(([name,n])=>typeof name==="string" && Number.isSafeInteger(n)&&n>=0)){
  throw Error("Unexpected execution packet");
}
const manifest={actions:packet.steps.map(([name])=>name),units:packet.steps.reduce((s,[,n])=>s+n,0)};
const result=await send("complete",{manifest,lease:packet.lease,fence:packet.fence});
console.log(JSON.stringify({job:result.job,revision:result.revision,phase:result.phase,manifest:result.manifest}));
