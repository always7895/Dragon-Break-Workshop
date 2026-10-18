export const meta = {
  name: 'exact-code-review',
  description: 'Independent read-only exact-diff review of one slice: several lenses, every claim quoted verbatim for mechanical verification',
  phases: [{ title: 'Review', detail: 'read-only lenses with verbatim quotes' }],
}

// args: { slice, author, base, delta, deltaSha, plan, planSection, taskFile, resultFile, evidenceIndex, context, lenses: [{key, focus}],
//         re-review only: interdiff, interdiffSha, dispositions; optional: agentType, model }
const A = args || {}
const COMMON = `You are an INDEPENDENT READ-ONLY CODE REVIEWER for the Skyrim-ModOps project (cwd D:\\Skyrim-ModOps-Codex-Workspace\\w). ${A.author || 'Another model'} wrote the bytes under review (slice ${A.slice}).
STRICT RULES:
- Use ONLY the Read, Grep and Glob tools. Do NOT use Bash, PowerShell, Edit, Write or anything that runs or changes something. Never run tests, MO2, the game or Steam.
- Every check you mark PASS and every finding MUST carry verbatim quotes {file, line, text}: "text" copied EXACTLY from ONE line of the CURRENT working-tree file (>= 20 characters, no ellipsis, no paraphrase; for a patch file you may quote a patch line including its leading +/-), "line" its 1-based line number as shown by Read. A check without such a quote is UNVERIFIED, never PASS. Quotes are verified mechanically afterwards; one fabricated quote discards your whole review.
- Read what you judge in full (Read with offset/limit across long files); never infer code you did not read.
Inputs:
- The exact diff under review: ${A.delta} (sha256 ${A.deltaSha}) = git diff ${A.base} for the slice's files; the working tree holds these bytes.
${A.interdiff ? `- THIS IS A RE-REVIEW: the changes since the last reviewed revision are ${A.interdiff} (sha256 ${A.interdiffSha}); the binding dispositions of the earlier findings are ${A.dispositions || '(see context)'}. Check every disposition row and everything else the interdiff changed.\n` : ''}- The reviewed plan: ${A.plan || '(none)'}${A.planSection ? `, section ${A.planSection}` : ''}, plus its invariants and every requirement it cites verbatim.
- The executor task ${A.taskFile || '(none)'} and report ${A.resultFile || '(none)'} (with its Interpretations), mutation evidence index ${A.evidenceIndex || '(none)'}.
- AGENTS.md: the safety boundaries; and docs/AUTONOMY-AMENDMENT.md (the Autonomy amendment) when the slice touches the automatic pipeline.
${A.context ? `Context: ${A.context}\n` : ''}Be adversarial: construct concrete inputs, states and races that the code accepts but the plan forbids, or rejects but the plan requires; check every plan contract of your lens against the code and the tests; check that tests really pin the rule (a mutation listed in the evidence index for it). Severity: P1 = violates a safety invariant (formal saves, the real or dedicated instance, no-restore-after-blocker, a PASS/DEFER where HARD_STOP is required, anything enabled) or a silent wrong verdict; P2 = a real defect or plan deviation that must be fixed before commit; P3 = minor. Do not report a finding without a concrete scenario.`

const QUOTE = { type: 'object', properties: { file: { type: 'string' }, line: { type: 'integer' }, text: { type: 'string' } }, required: ['file', 'line', 'text'] }
const SCHEMA = {
  type: 'object',
  properties: {
    lens: { type: 'string' },
    checks: { type: 'array', items: { type: 'object', properties: {
      id: { type: 'string' }, verdict: { type: 'string', enum: ['PASS', 'FAIL', 'UNVERIFIED'] }, summary: { type: 'string' },
      quotes: { type: 'array', items: QUOTE } }, required: ['id', 'verdict', 'summary', 'quotes'] } },
    findings: { type: 'array', items: { type: 'object', properties: {
      severity: { type: 'string', enum: ['P1', 'P2', 'P3'] }, title: { type: 'string' }, file: { type: 'string' }, line: { type: 'integer' },
      scenario: { type: 'string' }, fix: { type: 'string' }, quotes: { type: 'array', items: QUOTE } },
      required: ['severity', 'title', 'file', 'line', 'scenario', 'fix', 'quotes'] } },
  },
  required: ['lens', 'checks', 'findings'],
}

phase('Review')
const results = await parallel((A.lenses || []).map(l => () =>
  agent(`${COMMON}\n\nYOUR LENS: ${l.key}. ${l.focus}\n\nReturn the lens result through the structured output.`,
    // read-only lens: the exact-reviewer agent has only Read, Grep and Glob; Opus is pinned (args may override both)
    { label: `review:${l.key}`, phase: 'Review', schema: SCHEMA, effort: 'high', agentType: A.agentType || 'exact-reviewer', model: A.model || 'opus' })
    .then(r => r ? { ...r, lens: l.key } : null)))
const ok = results.filter(Boolean)
const missing = (A.lenses || []).map(l => l.key).filter(k => !ok.some(r => r.lens === k))
log(`${ok.length}/${(A.lenses || []).length} lenses; findings: ${ok.reduce((n, r) => n + r.findings.length, 0)}${missing.length ? `; MISSING: ${missing.join(', ')}` : ''}`)
return { lenses: ok, missing }
