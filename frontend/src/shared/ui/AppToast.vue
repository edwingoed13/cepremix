<script setup lang="ts">
import { useUiStore } from '@/shared/lib/ui.store'

const ui = useUiStore()
</script>

<template>
  <Teleport to="body">
    <TransitionGroup name="toast" tag="div" class="toaster">
      <div v-for="t in ui.toasts" :key="t.id" class="toast"><i />{{ t.message }}</div>
    </TransitionGroup>
  </Teleport>
</template>

<style scoped>
.toaster {
  position: fixed;
  left: 50%;
  transform: translateX(-50%);
  bottom: calc(var(--tabbar-h) + var(--mini-h) + env(safe-area-inset-bottom) + var(--space-3));
  z-index: 90;
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  width: max-content;
  max-width: 90vw;
  pointer-events: none;
}
.toast {
  display: flex;
  align-items: center;
  align-self: center;
  gap: 10px;
  background: var(--card), var(--bg-elev);
  color: var(--text);
  font-size: 14px;
  font-weight: 600;
  padding: 11px 18px 11px 14px;
  border: 1px solid var(--border-strong);
  border-radius: 18px;
  box-shadow: var(--shadow-2);
}
.toast i {
  flex: none;
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--grad-accent);
  box-shadow: 0 0 0 4px color-mix(in srgb, var(--accent) 18%, transparent);
}
.toast-enter-active,
.toast-leave-active {
  transition: opacity 0.25s ease, transform 0.35s var(--ease-spring);
}
.toast-enter-from,
.toast-leave-to {
  opacity: 0;
  transform: translateY(14px) scale(0.95);
}
</style>
