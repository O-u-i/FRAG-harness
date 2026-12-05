'use strict';
const { createHash } = require('node:crypto');
function canonical(value) {
  if (Array.isArray(value)) return '[' + value.map(canonical).join(',') + ']';
  if (value && typeof value === 'object') return '{' + Object.keys(value).sort().map(key => JSON.stringify(key) + ':' + canonical(value[key])).join(',') + '}';
  return JSON.stringify(value);
}
function omit(pack, ids) {
  if ((pack.requiredEvidenceIds || []).some(id => ids.includes(id))) throw new Error('TOOL_TOKEN_BUDGET_TOO_SMALL_FOR_REQUIRED_EVIDENCE');
  const evidence = pack.evidence.filter(item => !ids.includes(item.evidenceId));
  const kept = new Set(evidence.map(item => item.evidenceId));
  return { ...pack, evidence, sourceBindings: pack.sourceBindings.filter(item => item.evidenceIds.some(id => kept.has(id)))
    .map(item => ({ ...item, evidenceIds: item.evidenceIds.filter(id => kept.has(id)) })),
    budget: { maxBytes: pack.budget.maxBytes, omittedEvidenceIds: [...new Set([...pack.budget.omittedEvidenceIds, ...ids])].sort() } };
}
function digest(text) { return createHash('sha256').update(text, 'utf8').digest('hex'); }
async function fitPack(pack, tokenizer, cancellation, maxTokens = 0) {
  const omitted = [];
  let value = pack, tokens = null;
  if (maxTokens && !tokenizer) throw new Error('TOOL_TOKEN_BUDGET_REQUIRES_TOKENIZER');
  if (tokenizer) {
    if (!Number.isSafeInteger(tokenizer.tokenBudget) || tokenizer.tokenBudget < 1) throw new Error('TOOL_TOKEN_BUDGET_INVALID');
    const cap = Math.min(tokenizer.tokenBudget, maxTokens || tokenizer.tokenBudget);
    for (;;) {
      if (cancellation.isCancellationRequested) throw new Error('TOOL_CANCELLED');
      tokens = await tokenizer.countTokens(canonical(value), cancellation);
      if (cancellation.isCancellationRequested) throw new Error('TOOL_CANCELLED');
      if (!Number.isSafeInteger(tokens) || tokens < 0) throw new Error('TOOL_TOKEN_BUDGET_INVALID');
      if (tokens <= cap) break;
      if (!value.evidence.length) throw new Error('TOOL_TOKEN_BUDGET_TOO_SMALL_FOR_METADATA_AND_MEMORY');
      const optional = value.evidence.filter(item => !(pack.requiredEvidenceIds || []).includes(item.evidenceId));
      if (!optional.length) throw new Error('TOOL_TOKEN_BUDGET_TOO_SMALL_FOR_REQUIRED_EVIDENCE');
      omitted.push(optional[optional.length - 1].evidenceId);
      value = omit(pack, omitted);
    }
  }
  return { omitted, tokens };
}
module.exports = { canonical, digest, omit, fitPack };
