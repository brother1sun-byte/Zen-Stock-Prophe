const hasText = value => typeof value === 'string' && value.trim().length > 0
const isTime = value => hasText(value) && Number.isFinite(Date.parse(value))
export const freshnessLabels = {
  ARCHIVED: '過去の計画', FUTURE: '将来の計画',
  UNVERIFIED: '期間を確認できません', WITHIN_DECLARED_WINDOW: '申告された期間内',
}

export function readAbcResponse(httpStatus, body) {
  const invalid = { status: 'failed', reason: '応答形式を確認できません。' }
  if (!hasText(body?.candidateId) || !['PRODUCT', 'SYNTHETIC'].includes(body.dataScope)
      || !isTime(body.retrievedAt)) return invalid
  if ((httpStatus === 404 && body.status === 'missing')
      || (httpStatus === 503 && body.status === 'unavailable')) {
    return hasText(body.reason) ? body : invalid
  }
  const result = body.plan
  const definition = result?.plan?.definition
  if (httpStatus !== 200 || body.status !== 'available' || !isTime(body.asOf)
      || (body.publishedAt !== undefined && !isTime(body.publishedAt))
      || typeof body.freshness !== 'string' || !Object.hasOwn(freshnessLabels, body.freshness)
      || ![result?.plan?.state, definition?.planId, definition?.market, definition?.tradingDate,
        definition?.inputVersion, definition?.evidenceStatus, result?.news?.status].every(hasText)
      || !isTime(definition.expiresAt) || result.ordersAuthorized !== false
      || result.producerAuthentication !== false || result.sourceAccepted !== false
      || !Array.isArray(result.checkAssessments) || !result.checkAssessments.every(row => hasText(row?.disposition))
      || ![true, false, null].includes(result.news.requiredGateMet)
      || !Array.isArray(result.producerFacts) || !result.producerFacts.every(fact => hasText(fact?.role))) return invalid
  return body
}

export function applyAbcResponse(previous, response) {
  if (response.status === 'available') return { response, result: response }
  if (response.status === 'offline') return { response, result: previous }
  const sameSource = response.status === 'unavailable'
    && previous?.candidateId === response.candidateId && previous?.dataScope === response.dataScope
  return { response, result: sameSource ? previous : null }
}
