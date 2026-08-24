// Same-origin deployment (Docker Compose, or a single Render web service
// serving both frontend and API): leave this empty. All fetch calls below
// will hit relative /api/... paths on whatever origin served this page.
//
// Split hosting (e.g. this frontend on GitHub Pages, backend on Render):
// set this to your backend's full origin, e.g.:
//   window.VERIBORDER_API_BASE = "https://veriborder-api.onrender.com";
// The backend's FRONTEND_ORIGINS env var must then include this page's
// origin (your github.io URL) so CORS allows the cross-site request, and
// COOKIE_SECURE=true / COOKIE_SAMESITE=none must be set on the backend so
// the session cookie survives the cross-site request. See README.md.
// This placeholder is substituted automatically by the GitHub Pages deploy
// workflow (.github/workflows/gh-pages.yml) using the API_BASE_URL repo
// variable. Left as-is (local Docker Compose, where this file is served by
// the backend itself), it falls back to same-origin.
const _apiBasePlaceholder = "__API_BASE_URL__";
window.VERIBORDER_API_BASE = _apiBasePlaceholder.startsWith("__") ? "" : _apiBasePlaceholder;
