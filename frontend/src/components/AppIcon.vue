<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{ name: string; size?: number | string; strokeWidth?: number }>(),
  { size: 20, strokeWidth: 1.8 },
)

/* 线性图标库（24x24 viewBox，内部 SVG 片段） */
const ICONS: Record<string, string> = {
  pin: '<path d="m15 3 6 6-3 1-4 5 .5 3.5-9-9L9 10l5-4zM10 14l-7 7"/>',
  channels: '<rect x="3" y="3" width="7" height="7" rx="2"/><rect x="14" y="3" width="7" height="7" rx="2"/><rect x="3" y="14" width="7" height="7" rx="2"/><rect x="14" y="14" width="7" height="7" rx="2"/>',
  phone: '<rect x="5.5" y="2" width="13" height="20" rx="3"/><path d="M10 18.5h4M10 5h4"/>',
  home: '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h4.5v-6.5h3V21H18a1 1 0 0 0 1-1V9.5"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.6-3.6"/>',
  calendar: '<rect x="3" y="5" width="18" height="16" rx="2.5"/><path d="M8 3v4M16 3v4M3 10h18"/>',
  download: '<path d="M12 3v12"/><path d="m7.5 10.5 4.5 4.5 4.5-4.5"/><path d="M4 20h16"/>',
  bookmark: '<path d="M6.5 3.5h11a1 1 0 0 1 1 1V21l-6.5-4-6.5 4V4.5a1 1 0 0 1 1-1Z"/>',
  heart: '<path d="M12 20.5S4.5 16 3 11.4C2 8 4.3 5 7.4 5c1.9 0 3.5 1 4.6 2.5C13.1 6 14.7 5 16.6 5 19.7 5 22 8 21 11.4c-1.5 4.6-9 9.1-9 9.1Z"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
  settings: '<path d="M4 6h9M17 6h3M4 12h3M11 12h9M4 18h7M15 18h5"/><circle cx="15" cy="6" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="13" cy="18" r="2"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.2M12 19.3v2.2M4.6 4.6 6.2 6.2M17.8 17.8l1.6 1.6M2.5 12h2.2M19.3 12h2.2M4.6 19.4l1.6-1.6M17.8 6.2l1.6-1.6"/>',
  moon: '<path d="M20.5 13.2A8.6 8.6 0 1 1 10.8 3.5a6.8 6.8 0 0 0 9.7 9.7Z"/>',
  play: '<path d="M8 5.2v13.6a.8.8 0 0 0 1.2.7l11-6.8a.8.8 0 0 0 0-1.4l-11-6.8A.8.8 0 0 0 8 5.2Z" fill="currentColor" stroke="none"/>',
  pause: '<rect x="6" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/><rect x="14" y="4.5" width="4" height="15" rx="1.2" fill="currentColor" stroke="none"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  refresh: '<path d="M20 11.5a8 8 0 1 0-2.3 6.1"/><path d="M20 5v6.5h-6.5"/>',
  trash: '<path d="M4 7h16M9.5 7V4.5h5V7M6.5 7l1 12.5h9l1-12.5M10 11v5M14 11v5"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  'chevron-left': '<path d="m14.5 5-7 7 7 7"/>',
  'chevron-right': '<path d="m9.5 5 7 7-7 7"/>',
  'chevron-down': '<path d="m5 9.5 7 7 7-7"/>',
  'chevron-up': '<path d="m5 14.5 7-7 7 7"/>',
  eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="3"/>',
  film: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5"/>',
  external: '<path d="M14 4h6v6M20 4l-9 9M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"/>',
  filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
  'arrow-up': '<path d="M12 20V5M6 11l6-6 6 6"/>',
  'arrow-right': '<path d="M4 12h15M13 6l6 6-6 6"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.6v.2"/>',
  'alert-circle': '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V13M12 16.3v.2"/>',
  'thumbs-up': '<path d="M7 10.5v9.5H4.5a1 1 0 0 1-1-1v-7.5a1 1 0 0 1 1-1H7Zm0 0 4-7a2.2 2.2 0 0 1 3.6 2.3L13 10.5h5.2a2 2 0 0 1 1.9 2.6l-1.8 5.6a2 2 0 0 1-1.9 1.3H7"/>',
  reply: '<path d="M9.5 14.5 4.5 9.5l5-5"/><path d="M4.5 9.5h9.5a6 6 0 0 1 6 6v4"/>',
  link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1.3 1.3"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1.3-1.3"/>',
  copy: '<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5.5 15H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v.5"/>',
  flame: '<path d="M12 21c3.9 0 6.5-2.5 6.5-6.2 0-2.6-1.7-4.3-3-6.1-.9 1.4-1.8 1.9-2.7 2.3.3-3-1.4-6.3-3.9-8 0 3.6-3.4 6.2-3.4 11.3C5.5 18.3 8.1 21 12 21Z"/>',
  tv: '<rect x="3" y="6" width="18" height="12" rx="2.5"/><path d="M8 21h8M12 18v3"/>',
  folder: '<path d="M3.5 6.5a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2Z"/>',
  'hard-drive': '<rect x="3" y="13" width="18" height="7" rx="2"/><path d="M5.5 13 8 5.5h8l2.5 7.5M7 16.5h.2M10.5 16.5h.2"/>',
  zap: '<path d="M13 2.5 4.5 13.5H11l-1 8 8.5-11H12l1-8Z"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4.5 20.5a7.5 7.5 0 0 1 15 0"/>',
  tag: '<path d="M3.5 11.2V4.5a1 1 0 0 1 1-1h6.7a1 1 0 0 1 .7.3l8.8 8.8a1 1 0 0 1 0 1.4l-6.7 6.7a1 1 0 0 1-1.4 0L3.8 11.9a1 1 0 0 1-.3-.7Z"/><circle cx="8" cy="8" r="1.2" fill="currentColor" stroke="none"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/><path d="M12 14.5v2.5"/>',
  'lock-open': '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8 10.5V7.5a4 4 0 0 1 7.5-2"/><path d="M12 14.5v2.5"/>',
  logout: '<path d="M10 4H6.5A2.5 2.5 0 0 0 4 6.5v11A2.5 2.5 0 0 0 6.5 20H10"/><path d="M15 8l4 4-4 4M19 12H9"/>',
  'skip-forward': '<path d="M5 5.4v13.2a.6.6 0 0 0 .9.5l9.6-6.6a.6.6 0 0 0 0-1L5.9 4.9a.6.6 0 0 0-.9.5Z" fill="currentColor" stroke="none"/><path d="M19 5v14"/>',
  'skip-back': '<path d="M19 5.4v13.2a.6.6 0 0 1-.9.5l-9.6-6.6a.6.6 0 0 1 0-1l9.6-6.6a.6.6 0 0 1 .9.5Z" fill="currentColor" stroke="none"/><path d="M5 5v14"/>',
  repeat: '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/>',
  'repeat-one': '<path d="m17 2 4 4-4 4"/><path d="M3 11v-1a4 4 0 0 1 4-4h14"/><path d="m7 22-4-4 4-4"/><path d="M21 13v1a4 4 0 0 1-4 4H3"/><path d="m11 10 1.5-1.5V15"/>',
  shuffle: '<path d="M2 18h2.5c2 0 3.5-1 5-3l4.5-6c1.5-2 3-3 5-3H21"/><path d="m18 3 3 3-3 3"/><path d="M2 6h2.5c1.8 0 3.1.8 4.4 2.4"/><path d="M14.6 14.9c1.3 1.6 2.6 3.1 4.4 3.1H21"/><path d="m18 15 3 3-3 3"/>',
  'eye-off': '<path d="M4 4l16 16"/><path d="M9.5 5.9A9.6 9.6 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16.5 16.5 0 0 1-3 3.8M6.3 7.9A16 16 0 0 0 2.5 12S6 18.5 12 18.5c1.2 0 2.3-.2 3.3-.6"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  pencil: '<path d="M4 20h4.2L19.5 8.7a2 2 0 0 0 0-2.8l-1.4-1.4a2 2 0 0 0-2.8 0L4 15.8V20Z"/><path d="m13.5 6.5 4 4"/>',
  playlist: '<path d="M4 6h11M4 12h11M4 18h7"/><path d="m16.5 14 5 3-5 3z" fill="currentColor" stroke="none"/>',
  'playlist-plus': '<path d="M4 6h11M4 12h11M4 18h7"/><path d="M17.5 11v7M14 14.5h7"/>',
  grip: '<circle cx="9" cy="6" r="1.3" fill="currentColor" stroke="none"/><circle cx="15" cy="6" r="1.3" fill="currentColor" stroke="none"/><circle cx="9" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="15" cy="12" r="1.3" fill="currentColor" stroke="none"/><circle cx="9" cy="18" r="1.3" fill="currentColor" stroke="none"/><circle cx="15" cy="18" r="1.3" fill="currentColor" stroke="none"/>',
  languages: '<path d="M4 5h9M8.5 3v2"/><path d="M11.5 5c-.9 3.4-3.4 6.1-7.5 7.4"/><path d="M6.5 8.5c1 2 2.9 3.7 5.2 4.4"/><path d="m13.5 20.5 3.5-8.5 3.5 8.5"/><path d="M14.8 17.6h4.4"/>',
  bell: '<path d="M6 9.2a6 6 0 0 1 12 0c0 4 1.4 5.4 2 6.4H4c.6-1 2-2.4 2-6.4Z"/><path d="M9.8 19a2.3 2.3 0 0 0 4.4 0"/>',
  power: '<path d="M12 3.5v8.5"/><path d="M6.4 6.6a8 8 0 1 0 11.2 0"/>',
  archive: '<rect x="3" y="4" width="18" height="5" rx="1.6"/><path d="M5 9v9.5A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5V9"/><path d="M10 13h4"/>',
  upload: '<path d="M12 16V4.5"/><path d="m7.5 9 4.5-4.5L16.5 9"/><path d="M4 20h16"/>',
  database: '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.8"/><path d="M4.5 5.5v6c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-6"/><path d="M4.5 11.5v6c0 1.5 3.4 2.8 7.5 2.8s7.5-1.3 7.5-2.8v-6"/>',
  activity: '<path d="M3 12h4l2.5-7 4 14L16 12h5"/>',
  subtitles: '<rect x="2.5" y="4.5" width="19" height="15" rx="2.5"/><path d="M6.5 14.5h4.5M13.5 14.5h4M6.5 11h2.5M12 11h5.5"/>',
  keyboard: '<rect x="2.5" y="5.5" width="19" height="13" rx="2.5"/><path d="M6.5 9.5h.01M9.5 9.5h.01M12.5 9.5h.01M15.5 9.5h.01M17.8 9.5h.01M7 14h10"/>',
}

const body = computed(() => ICONS[props.name] ?? ICONS.info)
</script>

<template>
  <svg
    class="app-icon"
    :width="size"
    :height="size"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    :stroke-width="strokeWidth"
    stroke-linecap="round"
    stroke-linejoin="round"
    aria-hidden="true"
    focusable="false"
    v-html="body"
  />
</template>

<style scoped>
.app-icon {
  flex: none;
  display: inline-block;
  vertical-align: middle;
}
</style>
