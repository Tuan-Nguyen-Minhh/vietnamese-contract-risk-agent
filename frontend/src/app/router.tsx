/* eslint-disable react-refresh/only-export-components -- router tạm: component giữ chỗ nằm cùng định nghĩa route */
/**
 * Định tuyến SPA. AppLayout giữ sidebar quanh mọi màn.
 * TODO(review): nối NewReviewPage, SessionPage (Task 7, Task 8 đang viết song song).
 */
import { createBrowserRouter, type RouteObject } from 'react-router'
import AppLayout from './AppLayout'

// TODO(review): nối NewReviewPage, SessionPage
function NewReviewSlot() {
  return <div data-testid="new-review-slot" />
}
function SessionSlot() {
  return <div data-testid="session-slot" />
}

export const routes: RouteObject[] = [
  {
    element: <AppLayout />,
    children: [
      { path: '/', element: <NewReviewSlot /> },
      { path: '/s/:sessionId', element: <SessionSlot /> },
    ],
  },
]

export function createAppRouter() {
  return createBrowserRouter(routes)
}

export const router = createAppRouter()
