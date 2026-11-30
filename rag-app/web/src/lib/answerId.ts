/** Match rag_core.qa.application.promote.answer_source_id (SHA-256, first 16 hex). */
export async function answerSourceId(
  node: string,
  question: string,
  text: string,
): Promise<string> {
  const payload = `${node}\n${question}\n${text}`
  const data = new TextEncoder().encode(payload)
  const digest = await crypto.subtle.digest('SHA-256', data)
  const hex = [...new Uint8Array(digest)]
    .map((byte) => byte.toString(16).padStart(2, '0'))
    .join('')
  return `qa:${hex.slice(0, 16)}`
}
