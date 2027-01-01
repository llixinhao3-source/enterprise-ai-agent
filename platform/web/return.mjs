// The comparison uses only the latest reported minutes, never extrapolated.
export function estimate(feedback, models, hourly, extra, loss) {
  if (!feedback.timed || models.unknown) return null
  if (![hourly, extra, loss].every(n => Number.isFinite(n) && n >= 0 && n <= 1e9)) return null
  const value = feedback.saved * hourly / 60
  const spend = Number(models.known_cny) + extra
  const net = value - loss - spend
  return { value, spend, net, roi: spend ? net * 100 / spend : null }
}

// Coverage and break-even use distinct denominators, never scale up reports.
export function breakEven(result, saved, loss) {
  if (!result || saved <= 0) return null
  return (result.spend + loss) * 60 / saved
}

const valid = n => Number.isFinite(n) && n >= 0 && n <= 1e9
const priced = n => typeof n === 'string' && /^\d+(\.\d+)?$/.test(n) && valid(Number(n))

export function pairedNet(pair, hourly) {
  if (!pair?.count || !valid(hourly) || !priced(pair.planning_cny)) return null
  return (pair.manual - pair.assisted) * hourly / 60 - Number(pair.planning_cny)
}

// All assisted decisions get a human check. A wrong plan also needs full rework.
// The rule-only counterfactual delegates model-bound cases before that check.
export function compareBatch(runs, scene, {hourly, manual, check, overhead}) {
  if (![hourly, manual, check, overhead].every(valid)) return null
  const rows = key => runs[key].rows.filter(r => !scene || r.scene === scene)
  const model = rows('model'), hybrid = rows('hybrid')
  if (!model.length || model.length !== hybrid.length || model.some((r,i) =>
    r.case !== hybrid[i].case || r.scene !== hybrid[i].scene ||
    JSON.stringify(r.expected) !== JSON.stringify(hybrid[i].expected))) return null
  const n = model.length
  function option(key, input, delegated=0) {
    const errors = input.filter(r=>!r.correct).length
    const usage = input.filter(r=>r.usage).map(r=>r.usage)
    const minutes = input.length * check + (delegated + errors) * manual
    const missing = input.some(r=>r.error || (r.prompt && !r.usage)) ||
      usage.some(u=>!priced(u.estimated_cny))
    const fee = missing ? null : usage.reduce((sum,u)=>sum+Math.round(Number(u.estimated_cny)*1e6),0)/1e6
    const fixed = ['model','hybrid'].includes(key) ? overhead : 0
    return {key,minutes,calls:usage.length,fee,errors,delegated,
      correct: input.length-errors, assessed: input.length,
      total: missing ? null : minutes*hourly/60 + fee + fixed}
  }
  const automatic = hybrid.filter(r=>!r.usage && !r.error && r.path!=='model' && r.path!=='manual')
  const plans = [option('manual',[],n),option('rules',automatic,n-automatic.length),
    option('model',model),option('hybrid',hybrid)]
  const [,rules,,mixed] = plans
  return {n,plans,limit: mixed.total===null || rules.total===null ? null :
    (rules.minutes-mixed.minutes)*hourly/60 - mixed.fee + rules.fee}
}
