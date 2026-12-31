// The comparison uses only the latest reported minutes, never extrapolated.
export function estimate(feedback, models, hourly, extra, loss) {
  if (!feedback.timed || models.unknown) return null
  if (![hourly, extra, loss].every(n => Number.isFinite(n) && n >= 0 && n <= 1e9)) return null
  const value = feedback.saved * hourly / 60
  const spend = Number(models.known_cny) + extra
  const net = value - loss - spend
  return { value, spend, net, roi: spend ? net * 100 / spend : null }
}
