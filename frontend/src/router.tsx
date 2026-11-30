import {
  createBrowserRouter,
  type LoaderFunctionArgs,
  redirect,
} from 'react-router'
import { App } from './App'
import { createSession } from './api'
import { isLearned } from './brand'
import {
  brandsQuery,
  configQuery,
  queryClient,
  sessionQuery,
  sessionsQuery,
} from './queries'
import { RouteError } from './RouteError'
import { Setup } from './setup/Setup'
import { Studio } from './studio/Studio'
import { getUserId } from './user'

function toFirstBrand(screen: 'setup' | 'studio') {
  return async ({ params }: LoaderFunctionArgs) => {
    const [brands] = await Promise.all([
      queryClient.ensureQueryData(brandsQuery),
      queryClient.ensureQueryData(configQuery),
    ])
    if (!params.brandId && brands.length > 0) {
      return redirect(`/${screen}/${brands[0].id}`)
    }
    return null
  }
}

/** Opens the newest Session of the Brand, or a new one if it has none; a Brand not learned yet goes to Setup. */
async function studioLoader(args: LoaderFunctionArgs) {
  const toBrand = await toFirstBrand('studio')(args)
  const { brandId, sessionId } = args.params
  if (toBrand || !brandId) return toBrand
  const brands = await queryClient.ensureQueryData(brandsQuery)
  const brand = brands.find((b) => b.id === brandId)
  if (!brand) return redirect('/studio')
  if (sessionId) {
    const session = await queryClient
      .ensureQueryData(sessionQuery(sessionId))
      .catch(() => null)
    return session?.brand_id === brandId && session.user_id === getUserId()
      ? null
      : redirect(`/studio/${brandId}`)
  }
  const sessions = await queryClient.ensureQueryData(sessionsQuery(brandId))
  if (sessions[0]) return redirect(`/studio/${brandId}/${sessions[0].id}`)
  if (!isLearned(brand)) return redirect(`/setup/${brandId}`)
  const created = await createSession(brandId)
  queryClient.setQueryData(sessionQuery(created.id).queryKey, created)
  await queryClient.invalidateQueries(sessionsQuery(brandId))
  return redirect(`/studio/${brandId}/${created.id}`)
}

export const router = createBrowserRouter([
  {
    element: <App />,
    errorElement: <RouteError />,
    children: [
      { index: true, loader: () => redirect('/setup') },
      {
        path: 'setup/:brandId?',
        loader: toFirstBrand('setup'),
        element: <Setup />,
      },
      {
        path: 'studio/:brandId?/:sessionId?',
        loader: studioLoader,
        element: <Studio />,
      },
      { path: '*', loader: () => redirect('/setup') },
    ],
  },
])
