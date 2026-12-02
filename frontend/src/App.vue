<template>
  <header class="topbar">
    <div class="brand">CloudDisk<span>云盘</span></div>
    <div v-if="token" class="user">
      {{ me?.username || '已登录' }}
      <button class="ghost" @click="logout">退出</button>
    </div>
  </header>

  <main class="wrap">
    <section v-if="!token" class="card auth">
      <h1>{{ mode === 'login' ? '登录' : '注册' }}</h1>
      <label>用户名<input v-model.trim="username" autocomplete="username" /></label>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" /></label>
      <p v-if="error" class="error">{{ error }}</p>
      <button class="primary" :disabled="busy" @click="submitAuth">
        {{ busy ? '处理中…' : mode === 'login' ? '登录' : '注册并登录' }}
      </button>
      <button class="link" @click="toggleMode">
        {{ mode === 'login' ? '没有账号？去注册' : '已有账号？去登录' }}
      </button>
    </section>

    <template v-else>
      <section class="card toolbar">
        <div>
          <h1>我的文件</h1>
          <p class="muted">5MB 分片 · 秒传 · 断点续传 · 一致性哈希三节点</p>
        </div>
        <label class="upload-btn">
          {{ uploading ? `上传中 ${progress}%` : '上传文件' }}
          <input type="file" :disabled="uploading" @change="onFile" />
        </label>
      </section>

      <p v-if="error" class="error">{{ error }}</p>
      <p v-if="shareLink" class="share">
        分享链接（{{ shareExpires }} 过期）：<code>{{ shareLink }}</code>
      </p>

      <section class="card">
        <div class="tabs">
          <button :class="{ active: status === 'ready' }" @click="switchStatus('ready')">文件</button>
          <button :class="{ active: status === 'trash' }" @click="switchStatus('trash')">回收站</button>
          <button class="ghost refresh" :disabled="loading" @click="refresh">刷新</button>
        </div>

        <p v-if="loading" class="muted">加载中…</p>
        <p v-else-if="!files.length" class="muted">
          {{ status === 'ready' ? '还没有文件，先上传一个吧。' : '回收站是空的。' }}
        </p>
        <table v-else>
          <thead>
            <tr><th>文件名</th><th>大小</th><th>节点</th><th>操作</th></tr>
          </thead>
          <tbody>
            <tr v-for="f in files" :key="f.id">
              <td class="name">{{ f.name }}</td>
              <td>{{ fmtSize(f.size) }}</td>
              <td><span class="badge">{{ f.node || '-' }}</span></td>
              <td class="ops">
                <template v-if="status === 'ready'">
                  <a :href="`/api/files/${f.id}/download`">下载</a>
                  <button class="link" @click="doShare(f)">分享</button>
                  <button class="link danger" @click="doDelete(f)">删除</button>
                </template>
                <button v-else class="link" @click="doRestore(f)">还原</button>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </main>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import SparkMD5 from 'spark-md5'
import { api, getToken, setToken, uploadChunk } from './api'

const token = ref(getToken())
const mode = ref('login')
const username = ref('')
const password = ref('')
const me = ref(null)
const files = ref([])
const status = ref('ready')
const loading = ref(false)
const busy = ref(false)
const uploading = ref(false)
const progress = ref(0)
const error = ref('')
const shareLink = ref('')
const shareExpires = ref('')

function fmtSize(n) {
  if (n >= 1024 ** 3) return (n / 1024 ** 3).toFixed(2) + ' GB'
  if (n >= 1024 ** 2) return (n / 1024 ** 2).toFixed(2) + ' MB'
  if (n >= 1024) return (n / 1024).toFixed(1) + ' KB'
  return n + ' B'
}

function toggleMode() {
  mode.value = mode.value === 'login' ? 'register' : 'login'
  error.value = ''
}

async function submitAuth() {
  error.value = ''
  if (!username.value || password.value.length < 6) {
    error.value = '用户名不能为空，密码至少 6 位'
    return
  }
  busy.value = true
  try {
    if (mode.value === 'register') await api.register(username.value, password.value)
    const data = await api.login(username.value, password.value)
    setToken(data.token)
    token.value = data.token
    password.value = ''
    await boot()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

function logout() {
  setToken('')
  token.value = ''
  me.value = null
  files.value = []
}

async function boot() {
  me.value = await api.me()
  await refresh()
}

async function refresh() {
  loading.value = true
  try {
    files.value = await api.list(status.value)
  } catch (e) {
    error.value = e.message
  } finally {
    loading.value = false
  }
}

async function switchStatus(next) {
  status.value = next
  await refresh()
}

async function onFile(event) {
  const file = event.target.files?.[0]
  event.target.value = ''
  if (!file) return
  uploading.value = true
  progress.value = 0
  error.value = ''
  try {
    const buf = await file.arrayBuffer()
    const md5 = SparkMD5.ArrayBuffer.hash(buf)
    const info = await api.init(file.name, file.size, md5)
    if (info.exists) {
      progress.value = 100
    } else {
      for (let i = 0; i < info.total; i++) {
        if (info.uploaded.includes(i)) continue
        const start = i * info.chunk_size
        const blob = file.slice(start, Math.min(start + info.chunk_size, file.size))
        const chunkMd5 = SparkMD5.ArrayBuffer.hash(await blob.arrayBuffer())
        await uploadChunk(info.file_id, i, blob, chunkMd5)
        progress.value = Math.round(((i + 1) / info.total) * 100)
      }
      await api.complete(info.file_id)
    }
    await refresh()
  } catch (e) {
    error.value = e.message
  } finally {
    uploading.value = false
  }
}

async function doShare(f) {
  try {
    const data = await api.share(f.id)
    shareLink.value = new URL(data.url, window.location.origin).href
    shareExpires.value = new Date(data.expires_at * 1000).toLocaleString()
  } catch (e) {
    error.value = e.message
  }
}

async function doDelete(f) {
  try {
    await api.remove(f.id)
    await refresh()
  } catch (e) {
    error.value = e.message
  }
}

async function doRestore(f) {
  try {
    await api.restore(f.id)
    await refresh()
  } catch (e) {
    error.value = e.message
  }
}

onMounted(() => {
  if (token.value) boot().catch(() => logout())
})
</script>