// Serves ganor.ng on Cloudflare with the same addresses it had on GitHub Pages:
// /terms.html stays /terms.html, /terms works too, www goes to ganor.ng, and unknown pages get 404.html.
import { SCRIPT_HASHES } from "./script-hashes.js"

// Only the website's own scripts run, plus Cloudflare's visitor count. The join form may send to the two form services.
const CSP = [
  "default-src 'self'",
  `script-src 'self' ${SCRIPT_HASHES} https://static.cloudflareinsights.com`,
  "style-src 'self' 'unsafe-inline'",
  "img-src 'self' data:",
  "font-src 'self' data:",
  "connect-src 'self' https://cloudflareinsights.com https://formsubmit.co https://*.sibforms.com",
  "form-action 'self' https://app.ganor.ng https://formsubmit.co https://*.sibforms.com",
  "frame-ancestors 'self'",
  "frame-src 'none'",
  "object-src 'none'",
  "base-uri 'self'",
  "upgrade-insecure-requests",
].join("; ")

const HEADERS = {
  "Content-Security-Policy": CSP,
  "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
  "Strict-Transport-Security": "max-age=31536000",
  "X-Content-Type-Options": "nosniff",
  "X-Frame-Options": "SAMEORIGIN",
  "Referrer-Policy": "strict-origin-when-cross-origin",
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    if (url.hostname === "www.ganor.ng") return Response.redirect(`https://ganor.ng${url.pathname}${url.search}`, 301)
    if (request.method !== "GET" && request.method !== "HEAD") return new Response("Not allowed", { status: 405, headers: { Allow: "GET, HEAD" } })

    const file = (path) => env.ASSETS.fetch(new Request(new URL(path, url), request))
    const path = url.pathname
    const tries = path === "/" ? ["/index.html"] : /\.[a-z0-9]+$/i.test(path) ? [path] : path.endsWith("/") ? [`${path}index.html`] : [`${path}.html`]
    let res
    for (const p of tries) { res = await file(p); if (res.status !== 404) break }
    let status = res.status
    if (status === 404) { res = await env.ASSETS.fetch(new URL("/404.html", url)); status = 404 }
    const out = new Response(res.body, { status, headers: res.headers })
    for (const [k, v] of Object.entries(HEADERS)) out.headers.set(k, v)
    return out
  },
}
