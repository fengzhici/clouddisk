const TOKEN_KEY = 'clouddisk_token'

export const getToken = () => localStorage.getItem(TOKEN_KEY) || ''
export const setToken = (t) => {
  if (t) localStorage.setItem(TOKEN_KEY, t)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request(path, { method = 'GET', body, headers = {} } = {}) {
  const token = getToken()
  const res = await fetch(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...headers
    },
    body: body === undefined ? undefined : JSON.stringify(body)
  })
  if (!res.ok) {
    let message = `HTTP ${res.status}`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') message = data.detail
    } catch {
      /* keep default message */
    }
    throw new Error(message)
  }
  return res.status === 204 ? null : res.json()
}

export const api = {
  register: (username, password) =>
    request('/api/auth/register', { method: 'POST', body: { username, password } }),
  login: (username, password) =>
    request('/api/auth/login', { method: 'POST', body: { username, password } }),
  me: () => request('/api/auth/me'),
  list: (status = 'ready') => request(`/api/files?status_filter=${status}`),
  init: (name, size, md5) =>
    request('/api/files/init', { method: 'POST', body: { name, size, md5 } }),
  complete: (fileId) => request(`/api/files/${fileId}/complete`, { method: 'POST' }),
  remove: (fileId) => request(`/api/files/${fileId}`, { method: 'DELETE' }),
  restore: (fileId) => request(`/api/files/${fileId}/restore`, { method: 'POST' }),
  share: (fileId) => request(`/api/files/${fileId}/share`, { method: 'POST', body: {} }),
  stats: () => request('/api/admin/stats')
}

export async function uploadChunk(fileId, idx, blob, md5) {
  const res = await fetch(`/api/files/${fileId}/chunks/${idx}`, {
    method: 'PUT',
    headers: {
      Authorization: `Bearer ${getToken()}`,
      'X-Chunk-MD5': md5,
      'Content-Type': 'application/octet-stream'
    },
    body: blob
  })
  if (!res.ok) {
    const data = await res.json().catch(() => ({}))
    throw new Error(data.detail || `分片 ${idx} 上传失败`)
  }
  return res.json()
}

export const downloadUrl = (fileId) => `/api/files/${fileId}/download`