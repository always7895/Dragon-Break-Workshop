export const meta = {
  name: 'exact-plan-review',
  description: 'Independent read-only review of an operation plan and its tool before a live operation: several lenses, every claim quoted verbatim for mechanical verification',
  phases: [{ title: 'Review', detail: 'read-only lenses with verbatim quotes' }],
}

// args: { subject, inputs: [string], context, lenses: [{key, focus}]; optional: agentType, model }
const A = args || {}
const COMMON = `You are an INDEPENDENT READ-ONLY REVIEWER for the Skyrim-ModOps project (cwd D:\\Skyrim-ModOps-Codex-Workspace\\w). Subject: ${A.subject}. This is a Roles item (4) review of a written plan (and its tool, if any) before a live operation runs; nothing has run yet unless the context says so.
STRICT RULES:
- Use ONLY the Read, Grep and Glob tools. Do NOT use Bash, PowerShell, Edit, Write or anything that runs or changes something. Never run the tool, MO2, the game or Steam.
- Every check you mark PASS and every finding MUST carry verbatim quotes {file, line, text}: "text" copied EXACTLY from ONE line of the CURRENT file (>= 20 characters, no ellipsis, no paraphrase), "line" its 1-based line number as shown by Read. A check without such a quote is UNVERIFIED, never PASS. Quotes are verified mechanically afterwards; one fabricated quote discards your whole review.
- Read what you judge in full; never infer code you did not read.
Inputs (exact bytes):
${(A.inputs || []).map(s => '- ' + s).join('\n')}
Context: ${A.context || '(none)'}
Be adversarial: construct concrete states (an already-running process, a dialog, a slow machine, a hung process, a wrong or real path, a partially done earlier attempt, a link or reparse point, a cloud placeholder) that the tool accepts but the plan forbids, or that would touch anything outside the plan's scope (the real MO2 instance, formal saves, the game folder, Steam, the registry, the network, credentials). Severity: P1 = can touch the real instance, formal saves or anything outside scope, starts something the plan does not, leaves a process running, or reports PASS on a failed run; P2 = a real defect or plan deviation that must be fixed before it runs; P3 = minor. Do not report a finding without a concrete scenario.`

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
