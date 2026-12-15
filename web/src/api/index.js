// 浏览器只调 FastAPI；Tongye 后端和模型 Key 都不出现在前端
const BASE = (import.meta.env.VITE_API_BASE || '/api').replace(/\/$/, '')

async function request(path, options = {}) {
  const init = { ...options, headers: { Accept: 'application/json', ...(options.headers || {}) } }
  if (options.body !== undefined) {
    init.body = JSON.stringify(options.body)
    init.headers['Content-Type'] = 'application/json'
  }
  const res = await fetch(BASE + path, init)
  let data = null
  try { data = await res.json() } catch { /* 空响应 */ }
  if (!res.ok) {
    const error = new Error((data && data.detail) || `请求失败 ${res.status}`)
    error.status = res.status   // 调用方要按状态码分流（比如 404 表示「还没有」而不是故障）
    throw error
  }
  return data
}

export const api = {
  health: () => request('/health'),
  config: () => request('/config'),
  characters: () => request('/characters'),
  diary: (date) => request(`/diaries/${date}`),
  saveDiary: (date, body) => request(`/diaries/${date}`, { method: 'PUT', body }),
  diaries: () => request('/diaries'),
  models: () => request('/models'),
  createModel: (body) => request('/models', { method: 'POST', body }),
  updateModel: (id, body) => request(`/models/${id}`, { method: 'PUT', body }),
  deleteModel: (id) => request(`/models/${id}`, { method: 'DELETE' }),
  routeModel: (body) => request('/models/route', { method: 'POST', body }),
  testModel: (id) => request(`/models/${id}/test`, { method: 'POST' }),
  importEnvModel: () => request('/models/import-env', { method: 'POST' }),

  emotions: (month) => request('/emotions' + (month ? `?month=${encodeURIComponent(month)}` : '')),
  letters: () => request('/letters'),
  letterSettings: () => request('/letters/settings'),
  saveLetterSettings: (body) => request('/letters/settings', { method: 'PUT', body }),
  writeLetter: (body) => request('/letters', { method: 'POST', body }),
  readLetter: (id) => request(`/letters/${id}/read`, { method: 'POST' }),
  deleteLetter: (id) => request(`/letters/${id}`, { method: 'DELETE' }),
  mention: (body) => request('/mentions', { method: 'POST', body }),
  deleteReply: (id) => request(`/replies/${id}`, { method: 'DELETE' }),
  regenerate: (id) => request(`/replies/${id}/regenerate`, { method: 'POST' }),
  summon: (id, body) => request(`/characters/${id}/summon`, { method: 'POST', body }),
  threads: (date) => request(`/threads/${date}`),
  sendThread: (date, id, body) => request(`/threads/${date}/${id}`, { method: 'POST', body }),
  subscriptions: () => request('/subscriptions'),
  toggleSubscription: (id) => request(`/subscriptions/${id}`, { method: 'POST' }),
  profile: () => request('/profile'),
  saveProfile: (body) => request('/profile', { method: 'PUT', body }),
  memories: (id) => request(`/characters/${id}/memories`),
  addMemory: (id, body) => request(`/characters/${id}/memories`, { method: 'POST', body }),
  updateMemory: (id, mid, body) => request(`/characters/${id}/memories/${mid}`, { method: 'PUT', body }),
  deleteMemory: (id, mid) => request(`/characters/${id}/memories/${mid}`, { method: 'DELETE' }),
  timers: (id) => request(`/characters/${id}/timers`),
  addTimer: (id, body) => request(`/characters/${id}/timers`, { method: 'POST', body }),
  deleteTimer: (id, tid) => request(`/characters/${id}/timers/${tid}`, { method: 'DELETE' }),
  createCharacter: (body) => request('/characters', { method: 'POST', body }),
  updateCharacter: (id, body) => request(`/characters/${id}`, { method: 'PUT', body }),
  deleteCharacter: (id) => request(`/characters/${id}`, { method: 'DELETE' }),
  makeScrapbook: (date, body = {}) => request(`/scrapbook/${date}`, { method: 'POST', body }),
  scrapbookKit: () => request('/scrapbook/kit'),
  scrapbooks: () => request('/scrapbooks'),
  scrapbookExists: (date) => request(`/scrapbook/${date}/exists`),
  scrapbookPage: (date) => request(`/scrapbook/${date}/page`),
  saveScrapbookPage: (date, body) => request(`/scrapbook/${date}/page`, { method: 'PUT', body }),
}
