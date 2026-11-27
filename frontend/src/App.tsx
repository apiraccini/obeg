import { NavLink, Outlet, useMatch, useNavigate, useParams } from 'react-router'
import { ThemeToggle } from './ThemeToggle'
import { UserPicker } from './UserPicker'

export function App() {
  const { brandId = '' } = useParams()
  const inStudio = useMatch('/studio/*')
  const navigate = useNavigate()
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
        <UserPicker
          onSwitch={() => inStudio && navigate(`/studio/${brandId}`)}
        />
        <ThemeToggle />
      </header>
      <main>
        <Outlet />
      </main>
    </>
  )
}
