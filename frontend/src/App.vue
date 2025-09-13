<script setup>
import { ref, onMounted, nextTick, watch } from 'vue'
import {
  NLayout, NLayoutHeader, NLayoutContent, NCard, NForm, NFormItem,
  NInput, NButton, NSelect, NDivider, NText
} from 'naive-ui'

const apiBase = window.location.origin.includes('localhost:5173')
  ? 'http://localhost:8000' : window.location.origin

// -------- Nav (JS only: no TS generics) --------
const page = ref('chat')
const navItems = [
  { key: 'chat',  label: 'Chat' },
  { key: 'sec',   label: 'Ingest from SEC' },
  { key: 'upload',label: 'Upload PDF' }
]

// -------- Session / chat state --------
const sessionId = ref(localStorage.getItem('finrag_session') || '')
function saveSession(id){ sessionId.value = id; localStorage.setItem('finrag_session', id) }

const messages = ref([
  { role: 'assistant', content: 'Hi! Ask about any ingested 10-K/10-Q. Use the nav above to ingest documents.' }
])
const chatQ = ref('')
const loading = ref(false)
const topK = ref(8)

function scrollToBottom(){
  nextTick(() => {
    const el = document.getElementById('chat-scroll')
    if (el) el.scrollTop = el.scrollHeight
  })
}
watch(messages, scrollToBottom, { deep: true })

async function ask(){
  const q = chatQ.value.trim()
  if (!q || loading.value) return
  messages.value.push({ role: 'user', content: q })
  chatQ.value = ''
  loading.value = true
  try {
    const r = await fetch(`${apiBase}/chat`, {
      method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ session_id: sessionId.value, query: q, top_k: Math.min(Number(topK.value)||8, 20) })
    })
    if (!r.ok) {
      const msg = await r.text().catch(()=> '')
      throw new Error(`HTTP ${r.status}: ${msg}`)
    }
    const js = await r.json()
    saveSession(js.session_id)
    messages.value.push({ role: 'assistant', content: js.answer || '(no answer)' })
  } catch (err) {
    messages.value.push({ role: 'assistant', content: `⚠️ ${err?.message || err}` })
  } finally {
    loading.value = false
  }
}

function onChatKeydown(e){
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    ask()
  }
}

// -------- Ingest from SEC --------
const secTicker = ref('AAPL')
const secForm = ref('10-K')
const secLimit = ref(1)

async function ingestSEC(){
  const fd = new FormData()
  fd.append('ticker', secTicker.value)
  fd.append('form', secForm.value)
  fd.append('limit', String(secLimit.value))
  try {
    const r = await fetch(`${apiBase}/ingest/sec`, { method:'POST', body: fd })
    if (!r.ok) {
      const text = await r.text().catch(()=> '')
      throw new Error(`HTTP ${r.status}: ${text}`)
    }
    const js = await r.json()
    alert(`Ingested ${js.results?.length || 0} filing(s) for ${secTicker.value}`)
    await listDocs()
    page.value = 'chat'
  } catch (e) {
    alert(`SEC ingest failed: ${e?.message || e}`)
  }
}

// -------- Upload PDF --------
const upCompany = ref('')
const upForm = ref('')
const upDate = ref('')
const upFile = ref(null)

async function ingestUpload(){
  if (!upFile.value) { alert('Choose a PDF first'); return }
  const fd = new FormData()
  fd.append('file', upFile.value?.file || upFile.value?.files?.[0]?.file)
  fd.append('company', upCompany.value)
  fd.append('form', upForm.value)
  fd.append('filing_date', upDate.value)
  const r = await fetch(`${apiBase}/ingest/upload`, { method:'POST', body: fd })
  if (!r.ok) {
    const text = await r.text().catch(()=> '')
    alert(`Upload failed: ${r.status} ${text}`); return
  }
  const js = await r.json()
  alert(`Uploaded ${js.doc_id}`)
  await listDocs()
  page.value = 'chat'
}

// -------- Docs (optional to render later) --------
const docs = ref([])
async function listDocs(){
  const r = await fetch(`${apiBase}/docs/list`)
  const js = await r.json()
  docs.value = js.docs || []
}
onMounted(listDocs)
</script>

<template>
  <n-layout class="layout">
    <n-layout-header class="header">
      <div class="brand">
        <img src="/vite.svg" alt="" class="logo"/>
        <span class="title">Readgar</span>
      </div>

      <!-- Pill nav -->
      <div class="pill-nav" role="tablist" aria-label="Main">
        <button
          v-for="item in navItems"
          :key="item.key"
          class="pill-btn"
          :class="{ active: page === item.key }"
          @click="page = item.key"
          role="tab"
          :aria-selected="page === item.key"
        >
          {{ item.label }}
        </button>
      </div>
    </n-layout-header>

    <n-layout-content class="content">
      <!-- CHAT PAGE -->
      <div v-if="page === 'chat'" class="chat-wrap">
        <div id="chat-scroll" class="chat-scroll">
          <div v-for="(m, idx) in messages" :key="idx" class="msg" :class="m.role">
            <div class="bubble">
              <pre>{{ m.content }}</pre>
            </div>
          </div>

          <!-- typing bubble -->
          <div v-if="loading" class="msg assistant">
            <div class="bubble typing">
              <span class="dot"></span><span class="dot"></span><span class="dot"></span>
            </div>
          </div>
        </div>

        <div class="composer">
          <n-input
            v-model:value="chatQ"
            type="textarea"
            :autosize="{ minRows: 1, maxRows: 8 }"
            placeholder="Message Gen-Fin-RAG…"
            @keydown="onChatKeydown"
          />
          <div class="composer-actions">
            <n-input v-model:value="topK" style="width:90px" placeholder="Top-K" />
            <n-button type="primary" @click="ask" :disabled="loading">Ask</n-button>
          </div>
        </div>
        <div class="session-hint">
          <n-text depth="3">Session: {{ sessionId || 'new' }}</n-text>
        </div>
      </div>

      <!-- SEC PAGE -->
      <n-card v-else-if="page === 'sec'" class="pane">
        <h3>Ingest from SEC</h3>
        <n-form label-placement="left" label-width="110">
          <n-form-item label="Ticker"><n-input v-model:value="secTicker" placeholder="AAPL"/></n-form-item>
          <n-form-item label="Form">
            <n-select v-model:value="secForm" :options="[{label:'10-K',value:'10-K'},{label:'10-Q',value:'10-Q'}]"/>
          </n-form-item>
          <n-form-item label="Count"><n-input v-model:value="secLimit" placeholder="1"/></n-form-item>
          <n-button type="primary" @click="ingestSEC">Fetch + Ingest</n-button>
        </n-form>
        <n-divider/>
        <small>Tip: Use a real SEC user agent in <code>.env</code> (name + email).</small>
      </n-card>

      <!-- UPLOAD PAGE -->
      <n-card v-else-if="page === 'upload'" class="pane">
        <h3>Upload PDF</h3>
        <n-form label-placement="left" label-width="110">
          <n-form-item label="Company"><n-input v-model:value="upCompany" placeholder="Company name"/></n-form-item>
          <n-form-item label="Form"><n-input v-model:value="upForm" placeholder="10-K or 10-Q"/></n-form-item>
          <n-form-item label="Date"><n-input v-model:value="upDate" placeholder="YYYY-MM-DD"/></n-form-item>
          <n-form-item label="PDF">
            <input type="file" accept="application/pdf"
                   @change="(e)=> upFile = (e.target?.files && e.target.files[0]) ? { file: e.target.files[0] } : null" />
          </n-form-item>
          <n-button type="primary" @click="ingestUpload">Upload + Ingest</n-button>
        </n-form>
      </n-card>
    </n-layout-content>
  </n-layout>
</template>

<style>
.layout { min-height: 100vh; background: #0b0b0c; color: #eee; }
.header {
  position: sticky; top: 0; z-index: 10;
  display: flex; align-items: center; justify-content: space-between;
  padding: 10px 16px; background: rgba(16,16,18,0.8); backdrop-filter: blur(8px);
  border-bottom: 1px solid rgba(255,255,255,0.06);
}
.brand { display: flex; align-items: center; gap: 10px; }
.logo { width: 22px; height: 22px; }
.title { font-weight: 600; letter-spacing: .2px; }

.pill-nav {
  display: inline-flex; gap: 4px; background: #1a1a1d; padding: 4px;
  border-radius: 999px; border: 1px solid rgba(255,255,255,0.08);
}
.pill-btn {
  appearance: none; border: 0; padding: 8px 14px; border-radius: 999px;
  color: #cfd2dc; background: transparent; cursor: pointer; font-weight: 500;
}
.pill-btn:hover { background: rgba(255,255,255,0.06); }
.pill-btn.active { background: #2b2b2f; color: white; box-shadow: inset 0 0 0 1px rgba(255,255,255,0.08); }

.content { padding: 16px; display: grid; place-items: center; }
.pane { width: 100%; max-width: 880px; }

.chat-wrap { width: 100%; max-width: 880px; display: grid; gap: 12px; }
.chat-scroll {
  height: calc(100vh - 220px);
  overflow: auto; padding: 8px; background: #0e0e11;
  border: 1px solid rgba(255,255,255,0.06); border-radius: 16px;
}
.msg { display: flex; margin: 10px 0; }
.msg.user { justify-content: flex-end; }
.msg.assistant { justify-content: flex-start; }
.bubble {
  max-width: 80%;
  padding: 12px 14px; border-radius: 14px; line-height: 1.4;
  border: 1px solid rgba(255,255,255,0.08);
  background: #15151a; color: #e8e8f0;
}
.msg.user .bubble { background: #2f3241; color: #e9ecff; border-color: rgba(255,255,255,0.14); }
.bubble pre { margin: 0; white-space: pre-wrap; word-wrap: break-word; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }

.typing { display: inline-flex; gap: 6px; align-items: center; }
.dot {
  width: 6px; height: 6px; border-radius: 50%;
  background: #cfd2dc; opacity: .65; animation: blink 1.2s infinite ease-in-out;
}
.dot:nth-child(2){ animation-delay: .2s }
.dot:nth-child(3){ animation-delay: .4s }
@keyframes blink { 0%, 80%, 100% { opacity:.25 } 40% { opacity:1 } }

.composer { display: grid; grid-template-columns: 1fr auto; gap: 10px; align-items: end; }
.composer .n-input { background: white; }
.composer-actions { display: flex; gap: 10px; }
.session-hint { text-align: right; color: #9aa0a6; font-size: 12px; }

body { font-family: system-ui, -apple-system, Segoe UI, Roboto, Arial; }
</style>
