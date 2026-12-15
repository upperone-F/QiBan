import { ref } from 'vue'

/**
 * 全局轻提示：操作结果不该出现在页面顶部的提示条里——
 * 用户点按钮的地方往往在页面下半截，滚回去看才知道成没成。
 */
const items = ref([])
let seq = 0

export function useToast() {
  function push(text, kind = 'ok', ms = 3200) {
    if (!text) return
    const id = ++seq
    items.value = [...items.value.slice(-2), { id, text: String(text), kind }]
    window.setTimeout(() => dismiss(id), ms)
  }

  function dismiss(id) {
    items.value = items.value.filter((t) => t.id !== id)
  }

  return {
    toasts: items,
    toast: (text) => push(text, 'ok'),
    toastError: (text) => push(text, 'bad', 5200),
    dismiss,
  }
}
