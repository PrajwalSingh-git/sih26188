const API = (import.meta.env.VITE_VERIBORDER_API_BASE || window.VERIBORDER_API_BASE || '').replace(/\/$/, '');

async function request(path, options = {}) {
  const headers = new Headers(options.headers || {});
  if (options.body && !(options.body instanceof FormData)) headers.set('Content-Type', 'application/json');
  let res;
  try {
    res = await fetch(`${API}${path}`, { ...options, headers, credentials: 'include', cache: 'no-store' });
  } catch {
    throw new Error('Could not reach the backend API. Is the server running?');
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try { const body = await res.json(); message = body.detail || message; } catch {}
    const err = new Error(message); err.status = res.status; throw err;
  }
  const type = res.headers.get('content-type') || '';
  return type.includes('application/json') ? res.json() : res;
}

const qs = params => new URLSearchParams(Object.entries(params).filter(([,v]) => v !== undefined && v !== null && v !== '')).toString();
export const api = {
  me: () => request('/api/auth/me'),
  login: (badge_id, password) => request('/api/auth/login', { method:'POST', body:JSON.stringify({badge_id,password}) }),
  logout: () => request('/api/auth/logout', { method:'POST' }),
  stats: () => request('/api/screenings/stats'),
  screenings: (params={}) => request(`/api/screenings?${qs(params)}`),
  screening: id => request(`/api/screenings/${id}`),
  review: id => request(`/api/screenings/${id}/review`),
  reviewHistory: id => request(`/api/screenings/${id}/review-history`),
  saveReview: (id,payload) => request(`/api/screenings/${id}/review`, {method:'POST',body:JSON.stringify(payload)}),
  briefing: id => request(`/api/screenings/${id}/briefing`, {method:'POST'}),
  screen: (document,face) => { const f=new FormData(); f.append('document',document); if(face) f.append('face',face); return request('/api/screenings',{method:'POST',body:f}); },
  demo: (document,face,doc_kind,face_kind) => { const f=new FormData(); f.append('document',document); if(face) f.append('face',face); return request(`/api/screenings/demo?${qs({doc_kind,face_kind})}`,{method:'POST',body:f}); },
  officers: params => request(`/api/admin/officers?${qs(params)}`),
  createOfficer: payload => request('/api/admin/officers',{method:'POST',body:JSON.stringify(payload)}),
  deactivateOfficer: id => request(`/api/admin/officers/${id}`,{method:'DELETE'}),
  auditEvents: params => request(`/api/admin/audit-events?${qs(params)}`),
  resetScreenings: () => request('/api/admin/screenings',{method:'DELETE'}),
  image: (id,type) => `${API}/api/screenings/${id}/${type}-image`,
  sample: name => `${API}/samples/${name}`,
};
