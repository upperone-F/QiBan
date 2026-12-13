import { onBeforeUnmount, ref } from 'vue'

/** 停止输入约 0.9 秒后保存；连续保存串行执行，避免旧请求覆盖新正文。 */
export function useAutoSave(save, delay = 900) {
  const status = ref('已保存')
  let timer = null
  let dirty = false
  let chain = Promise.resolve()

  function flush() {
    if (timer) { clearTimeout(timer); timer = null }
    if (!dirty) return chain
    dirty = false
    status.value = '保存中…'
    chain = chain
      .then(() => save())
      .then(() => { status.value = '已保存' })
      .catch((err) => { status.value = '保存失败'; console.error(err) })
    return chain
  }

  function mark() {
    dirty = true
    status.value = '未保存…'
    if (timer) clearTimeout(timer)
    timer = setTimeout(flush, delay)
  }

  onBeforeUnmount(flush)
  return { status, mark, flush }
}
