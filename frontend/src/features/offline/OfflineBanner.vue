<script setup lang="ts">
import { useOnline } from '@vueuse/core'
import { WifiOff } from 'lucide-vue-next'

const online = useOnline()
</script>

<template>
  <div v-if="!online" class="net">
    <WifiOff :size="14" /> Sin conexión · solo suena tu música descargada
  </div>
</template>

<style scoped>
.net {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: calc(8px + env(safe-area-inset-top)) var(--space-4) 8px;
  background: var(--surface-3);
  color: var(--text);
  font-size: 12px;
  font-weight: 600;
}
</style>
