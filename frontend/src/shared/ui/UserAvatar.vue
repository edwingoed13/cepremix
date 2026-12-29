<script setup lang="ts">
import { computed } from 'vue'
import { Disc3, Headphones, Music2, Sparkles } from 'lucide-vue-next'
import { colorFor, initials } from '@/shared/lib/identity'

const props = withDefaults(defineProps<{
  uid: string
  name: string
  avatarStyle?: string
  size?: number
}>(), { avatarStyle: 'initials', size: 40 })

const icons = { headphones: Headphones, music: Music2, disc: Disc3, star: Sparkles }
const icon = computed(() => icons[props.avatarStyle as keyof typeof icons] ?? null)
</script>

<template>
  <span class="user-avatar" :style="{ '--avatar-color': colorFor(uid), '--avatar-font': `${size}px`, width: `${size}px`, height: `${size}px` }" aria-hidden="true">
    <component :is="icon" v-if="icon" :size="Math.round(size * .48)" :stroke-width="2" />
    <span v-else>{{ initials(name) }}</span>
  </span>
</template>

<style scoped>
.user-avatar {
  display: inline-grid;
  place-items: center;
  flex: none;
  overflow: hidden;
  border: 1px solid rgba(255,255,255,.18);
  border-radius: 50%;
  background: linear-gradient(145deg, color-mix(in srgb, var(--avatar-color) 82%, #fff), var(--avatar-color));
  color: #fff;
  box-shadow: inset 0 1px 0 rgba(255,255,255,.18), 0 5px 14px rgba(0,0,0,.2);
  font-size: calc(var(--avatar-font, 40px) * .34);
  font-weight: 800;
  letter-spacing: -.03em;
}
</style>
