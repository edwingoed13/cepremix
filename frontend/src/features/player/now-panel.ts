import { useLocalStorage, useMediaQuery } from '@vueuse/core'

/** Panel "Sonando ahora": solo cabe en monitores anchos, y se recuerda si se ocultó. */
export const panelFits = useMediaQuery('(min-width: 1700px)')
export const panelWanted = useLocalStorage('player:panel', true)
