import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'

type Source = { title: string; url: string }
type Turn = { id: string; transcript: string; text: string; sources: Source[]; created_at: string }
type EventNote = { id: number; text: string; event_date: string; related_ids: number[] }
type Profile = { role: string; style: string; priorities: string[] }

async function api(path: string, token: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', 'Bearer ' + token)
  const response = await fetch('/api' + path, { ...options, headers })
  if (!response.ok) {
    const body = await response.json().catch(() => null)
    throw new Error(typeof body?.detail === 'string' ? body.detail : 'Ошибка API (' + response.status + ')')
  }
  return response
}

function App() {
  const [token, setToken] = useState(() => sessionStorage.getItem('voice-access-token') ?? '')
  const [tokenDraft, setTokenDraft] = useState(token)
  const [active, setActive] = useState<'chat' | 'events' | 'settings'>('chat')
  const [turns, setTurns] = useState<Turn[]>([])
  const [events, setEvents] = useState<EventNote[]>([])
  const [profile, setProfile] = useState<Profile | null>(null)
  const [description, setDescription] = useState('')
  const [text, setText] = useState('')
  const [recording, setRecording] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [audio, setAudio] = useState<{ id: string; url: string } | null>(null)
  const recorder = useRef<MediaRecorder | null>(null)
  const end = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let current = true
    const path = active === 'chat' ? '/turns' : active === 'events' ? '/events' : '/profile'
    api(path, token).then(response => response.json()).then(data => {
      if (!current) return
      if (active === 'chat') setTurns(data)
      if (active === 'events') setEvents(data)
      if (active === 'settings') setProfile(data)
    }).catch(err => { if (current) setError(err.message) })
    return () => { current = false }
  }, [token, active])

  useEffect(() => {
    if (turns.length) end.current?.scrollIntoView({ block: 'nearest' })
  }, [turns])

  useEffect(() => () => { if (audio) URL.revokeObjectURL(audio.url) }, [audio])

  async function play(id: string) {
    setError('')
    try {
      const response = await api('/turns/' + id + '/audio', token)
      setAudio({ id, url: URL.createObjectURL(await response.blob()) })
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function send(input: string | Blob) {
    setError('')
    setBusy(true)
    const form = new FormData()
    form.set('request_id', crypto.randomUUID())
    if (typeof input === 'string') form.set('text', input)
    else form.set('audio', input, 'recording')
    try {
      const result = await api('/turns', token, { method: 'POST', body: form }).then(response => response.json())
      setTurns(items => [...items.filter(item => item.id !== result.id), result])
      setText('')
      if (typeof input !== 'string') await play(result.id)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function toggleRecording() {
    if (recording) {
      recorder.current?.stop()
      return
    }
    setError('')
    let stream: MediaStream | undefined
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const media = new MediaRecorder(stream)
      const chunks: Blob[] = []
      const capture = stream
      let failed = false
      media.ondataavailable = event => { if (event.data.size) chunks.push(event.data) }
      media.onerror = () => {
        failed = true
        capture.getTracks().forEach(track => track.stop())
        setRecording(false)
        setError('Не удалось записать звук.')
      }
      media.onstop = () => {
        capture.getTracks().forEach(track => track.stop())
        recorder.current = null
        setRecording(false)
        if (!failed && chunks.length) void send(new Blob(chunks, { type: media.mimeType }))
        if (!failed && !chunks.length) setError('Запись пуста.')
      }
      media.start()
      recorder.current = media
      setRecording(true)
    } catch {
      stream?.getTracks().forEach(track => track.stop())
      setError('Микрофон недоступен. Проверьте разрешение на запись звука.')
    }
  }

  async function saveProfile() {
    setBusy(true)
    setError('')
    try {
      const result = await api('/profile', token, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ description }),
      }).then(response => response.json())
      setProfile(result)
      setDescription('')
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  function changeTab(tab: typeof active) {
    setError('')
    setActive(tab)
  }

  return <div className="shell">
    <aside className="rail">
      <div className="identity"><span className="mark" aria-hidden="true">∿</span><span>Голосовой<br/>блокнот</span></div>
      <nav aria-label="Разделы">
        <button className={active === 'chat' ? 'selected' : ''} onClick={() => changeTab('chat')}>Диалог</button>
        <button className={active === 'events' ? 'selected' : ''} onClick={() => changeTab('events')}>События</button>
        <button className={active === 'settings' ? 'selected' : ''} onClick={() => changeTab('settings')}>Настройки</button>
      </nav>
    </aside>
    <main>
      <header><h1>{active === 'chat' ? 'Диалог' : active === 'events' ? 'События' : 'Настройки'}</h1></header>
      {active === 'chat' && <>
        <section className="conversation" aria-label="Сообщения">
          {!turns.length && <div className="empty">
            <div className="wave" aria-hidden="true"><i/><i/><i/><i/><i/></div>
            <h2>Что найдём или запомним?</h2>
            <p>Запишите реплику или напишите сообщение.</p>
            <div className="examples">
              <button onClick={() => setText('Найди в Википедии, что такое Баухаус')}>Поискать в Википедии</button>
              <button onClick={() => setText('Подведи итог того, что мы нашли')}>Собрать сводку</button>
            </div>
          </div>}
          {turns.map(turn => <article key={turn.id} className="turn">
            <div className="user">{turn.transcript}</div>
            <div className="answer">
              <p>{turn.text}</p>
              {!!turn.sources.length && <details><summary>Источники · {turn.sources.length}</summary>
                <ul>{turn.sources.map(source => <li key={source.url}><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></li>)}</ul>
              </details>}
              {audio?.id === turn.id
                ? <audio controls autoPlay src={audio.url} />
                : <button className="listen" onClick={() => void play(turn.id)}>▷ Прослушать</button>}
            </div>
          </article>)}
          <div ref={end} />
        </section>
        <form className="composer" onSubmit={event => {
          event.preventDefault()
          if (text.trim() && !busy && !recording) void send(text.trim())
        }}>
          <button type="button" className={recording ? 'mic recording' : 'mic'} disabled={busy}
            onClick={() => void toggleRecording()} aria-label={recording ? 'Завершить запись' : 'Начать запись'}>
            {recording ? '■' : <svg aria-hidden="true" width="21" height="21" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11v1a7 7 0 0 0 14 0v-1M12 19v3m-3 0h6"/></svg>}
          </button>
          <input aria-label="Сообщение" value={text} onChange={event => setText(event.target.value)} maxLength={4000}
            placeholder={recording ? 'Идёт запись…' : busy ? 'Готовлю ответ…' : 'Напишите сообщение'} disabled={recording || busy}/>
          <button type="submit" className="send" disabled={busy || recording || !text.trim()} aria-label="Отправить">↑</button>
        </form>
      </>}
      {active === 'events' && <section className="panel">
        {events.length ? <ul className="events">{events.map(event => <li key={event.id}>
          <div>{event.text}</div>{event.event_date && <small>{event.event_date}</small>}
          {!!event.related_ids.length && <small>Связанные записи · {event.related_ids.join(', ')}</small>}
        </li>)}</ul> : <p>Пока пусто. Попросите бота запомнить событие в диалоге.</p>}
      </section>}
      {active === 'settings' && <section className="panel settings">
        <form onSubmit={event => { event.preventDefault(); if (description.trim()) void saveProfile() }}>
          <label htmlFor="description">Как должен отвечать бот?</label>
          <textarea id="description" rows={4} maxLength={4000} value={description}
            onChange={event => setDescription(event.target.value)}
            placeholder="Например, помогай изучать архитектуру, отвечай кратко и указывай источники."/>
          <button type="submit" className="primary" disabled={busy || !description.trim()}>Сохранить роль</button>
        </form>
        {profile && <div className="profile"><strong>{profile.role}</strong><p>{profile.style}</p>
          {!!profile.priorities.length && <ul>{profile.priorities.map(priority => <li key={priority}>{priority}</li>)}</ul>}
        </div>}
        <form onSubmit={event => {
          event.preventDefault()
          setError('')
          sessionStorage.setItem('voice-access-token', tokenDraft)
          setToken(tokenDraft)
        }}>
          <label htmlFor="token">Ключ доступа к серверу</label>
          <input id="token" type="password" autoComplete="off" value={tokenDraft} onChange={event => setTokenDraft(event.target.value)} />
          <button type="submit" className="primary">Подключиться</button>
        </form>
      </section>}
      {error && <div className="error" role="alert">{error}</div>}
    </main>
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
