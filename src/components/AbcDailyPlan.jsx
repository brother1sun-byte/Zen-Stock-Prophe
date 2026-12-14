import { useEffect, useState } from 'react'
import { applyAbcResponse, freshnessLabels, readAbcResponse } from '../utils/abcDailyPlan.js'

const requestTimeoutMs = 10_000

const reasonLabels = {
  missing_news_connection: 'ニュース入力の接続情報がありません',
  retained_original_missing: '参照する入力原本が不足しています',
  handoff_not_configured: '入力ファイルが未指定です',
  handoff_unavailable: '指定された入力ファイルを読み込めません',
  handoff_invalid: '入力の形式または内容を検証できません',
  missing_input_role: '必要な入力元が揃っていません',
  missing_binding_connection: 'チェックと入力元の対応が不足しています',
}

const timeFormat = new Intl.DateTimeFormat('ja-JP', {
  dateStyle: 'medium', timeStyle: 'long', timeZone: 'Asia/Tokyo',
})
function Timestamp({ value }) {
  return <time dateTime={value}>{timeFormat.format(new Date(value))}</time>
}

function PlanDetails({ result, current }) {
  const { plan, news, producerFacts, checkAssessments } = result.plan
  const definition = plan.definition
  const expiredAtRetrieval = Date.parse(definition.expiresAt) <= Date.parse(result.retrievedAt)
  const fields = [
    ['計画 ID', definition.planId],
    ['市場・取引日', `${definition.market} / ${definition.tradingDate}`],
    ['入力版', definition.inputVersion],
    ['データ区分', result.dataScope === 'SYNTHETIC' ? '架空入力（SYNTHETIC）' : '製品用の入力経路（PRODUCT）'],
    ['入力元の認証', '未認証・原本の出所は未確認'],
    ['候補 ID', result.candidateId],
    ['入力の基準日時', <Timestamp value={result.asOf} />],
    ...(result.publishedAt ? [['入力の発行日時', <Timestamp value={result.publishedAt} />]] : []),
    ['取得成功日時', <Timestamp value={result.retrievedAt} />],
    ['有効期限', <Timestamp value={definition.expiresAt} />],
    ['取得時の計画期間', `${freshnessLabels[result.freshness]}（${result.freshness}）`],
    ['計画状態', plan.state],
    ['根拠の確認状態', definition.evidenceStatus],
    ['ニュース接続', news.status],
    ['ニュース要件', news.requiredGateMet === null ? '未判定' : news.requiredGateMet ? '充足' : '未充足'],
    ['チェック判定', [...new Set(checkAssessments.map(row => row.disposition))].join('、') || '判定なし'],
    ['入力元', producerFacts.map(fact => fact.role).join('、') || '接続なし'],
  ]
  return <section className="abc-plan-card">
    <h2>{current ? '今回の取得結果' : '前回の取得結果（参考）'}</h2>
    {expiredAtRetrieval && <p>取得日時点で有効期限を過ぎています。</p>}
    {plan.state === 'WAITING_MANUAL' && <p>手動確認待ち</p>}
    <dl>{fields.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  </section>
}

export default function AbcDailyPlan() {
  const [attempt, setAttempt] = useState(0)
  const [{ response, result }, setView] = useState({ response: { status: 'loading' }, result: null })
  useEffect(() => {
    const controller = new AbortController()
    function finish(outcome) {
      if (!controller.signal.aborted) setView(prior => applyAbcResponse(prior.result, outcome))
    }
    const deadline = setTimeout(() => {
      finish({ status: 'offline', reason: '取得がタイムアウトしました。現在の候補と入力を確認できません。' })
      controller.abort()
    }, requestTimeoutMs)
    async function load() {
      let reply, body
      try {
        reply = await fetch('/api/abc/daily-plan', {
          signal: controller.signal, cache: 'no-store', mode: 'same-origin', redirect: 'error',
        })
        body = await reply.json()
      } catch (error) {
        finish(error instanceof SyntaxError
          ? { status: 'failed', reason: '応答形式を確認できません。' }
          : { status: 'offline', reason: '応答を受信できず、現在の候補と入力を確認できません。' })
        return
      } finally {
        clearTimeout(deadline)
      }
      finish(readAbcResponse(reply.status, body))
    }
    load()
    return () => {
      clearTimeout(deadline)
      controller.abort()
    }
  }, [attempt])
  const loading = response.status === 'loading'
  const current = response.status === 'available'
  function retry() {
    setView(prior => ({ ...prior, response: { status: 'loading' } }))
    setAttempt(count => count + 1)
  }
  const message = loading ? '入力を確認しています…' : current ? '取得成功'
    : response.status === 'missing' ? '入力がありません' : '取得に失敗しました'
  return <main className="abc-plan-page">
    <a href="/">ダッシュボードに戻る</a>
    <h1>ABC 日次計画</h1>
    <div className="abc-plan-controls">
      <p role="status">{message}{Object.hasOwn(reasonLabels, response.reason) && `。 ${reasonLabels[response.reason]}`}{response.reason && `（${response.reason}）`}</p>
      <button className="detail-toggle" type="button" onClick={retry} disabled={loading}>再取得</button>
    </div>
    {result && <PlanDetails result={result} current={current} />}
  </main>
}
