// The standalone Python host serves the archived card study; its live endpoints run in Java.
export const standalone = !!document.querySelector('meta[name="context-standalone"]') || location.port === '8091'
export function javaPage(hash: string) {
  if (!standalone) return hash
  const target = new URL('/', location.href)
  target.port = '8080'
  target.hash = hash
  return target.href
}
