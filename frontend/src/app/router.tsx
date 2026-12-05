/**
 * Định tuyến SPA. AppLayout giữ sidebar quanh mọi màn.
 */
import { createBrowserRouter, type RouteObject } from 'react-router'
import SessionPage from '../features/chat/SessionPage'
import NewReviewPage from '../features/upload/NewReviewPage'
import AppLayout from './AppLayout'

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/', element: <NewReviewPage /> },
      { path: '/s/:sessionId', element: <SessionPage /> },
    ],
  },
]

export function createAppRouter() {
  return createBrowserRouter(routes)
}

export const router = createAppRouter()
