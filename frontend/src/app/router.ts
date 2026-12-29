import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '@/features/auth/auth.store'

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: () => import('@/pages/HomePage.vue') },
    { path: '/search', name: 'search', component: () => import('@/pages/SearchPage.vue') },
    { path: '/rooms', name: 'rooms', component: () => import('@/pages/RoomsPage.vue') },
    { path: '/room/:id', name: 'room', component: () => import('@/pages/RoomPage.vue') },
    { path: '/playlist/:id', name: 'playlist', component: () => import('@/pages/PlaylistPage.vue') },
    { path: '/album/:id', name: 'album', component: () => import('@/pages/AlbumPage.vue') },
    { path: '/library', name: 'library', component: () => import('@/pages/LibraryPage.vue') },
    { path: '/settings', name: 'settings', component: () => import('@/pages/SettingsPage.vue') },
    { path: '/login', name: 'login', component: () => import('@/pages/LoginPage.vue') },
    // Protegida por Cloudflare Access: tras el código por correo, crea la sala y entra
    { path: '/acceso/crear-sala', name: 'access-create-room', component: () => import('@/pages/AccessCreateRoomPage.vue') },
    // También tras Cloudflare Access: termina el registro con el correo confirmado
    { path: '/acceso/registro', name: 'access-register', component: () => import('@/pages/AccessRegisterPage.vue') },
  ],
  scrollBehavior: () => ({ top: 0 }),
})

router.beforeEach(async (to) => {
  const auth = useAuthStore()
  if (!auth.ready) await auth.init()

  if (to.name === 'login') {
    if (!auth.isLoggedIn) return true
    const next = to.query.next
    return typeof next === 'string' && next.startsWith('/') && !next.startsWith('//')
      ? next
      : { name: 'home' }
  }

  if (!auth.isLoggedIn && to.name !== 'access-register') {
    return { name: 'login', query: { next: to.fullPath } }
  }
  return true
})
