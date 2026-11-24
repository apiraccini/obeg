import { useEffect, useState } from 'react'

type Health = { status: string }

function App() {
  const [status, setStatus] = useState('loading…')

  useEffect(() => {
    fetch('/api/health')
      .then((res) => res.json() as Promise<Health>)
      .then((data) => setStatus(data.status))
      .catch(() => setStatus('backend unreachable'))
  }, [])

  return (
    <main>
      <h1>obeg</h1>
      <p>Backend: {status}</p>
    </main>
  )
}

export default App
