import { NavLink, Outlet, useParams } from 'react-router'
import { ThemeToggle } from './ThemeToggle'

export function App() {
  const { brandId = '' } = useParams()
  const tabClass = ({ isActive }: { isActive: boolean }) =>
    isActive ? 'tab active' : 'tab'
  return (
    <>
      <header className="app-header">
        <span className="wordmark">obeg</span>
        <nav aria-label="Screens">
          <NavLink to={`/setup/${brandId}`} className={tabClass}>
            Setup
          </NavLink>
          <NavLink to={`/studio/${brandId}`} className={tabClass}>
            Studio
          </NavLink>
        </nav>
        <ThemeToggle />
      </header>
      <main>
        <Outlet />
      </main>
    </>
  )
}
