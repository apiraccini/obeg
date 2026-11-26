import { Setup } from './setup/Setup'
import { ThemeToggle } from './ThemeToggle'

function App() {
  return (
    <>
      <header className="app-header">
        <span className="wordmark">obeg</span>
        <nav aria-label="Screens">
          <span className="tab active" aria-current="page">
            Setup
          </span>
        </nav>
        <ThemeToggle />
      </header>
      <main>
        <Setup />
      </main>
    </>
  )
}

export default App
