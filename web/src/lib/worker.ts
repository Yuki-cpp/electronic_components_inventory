/** Asks a worker one thing. It ends with its reply, when it breaks down or takes too long, and when the user leaves. */
export function askWorker<Reply>(
  Kind: new () => Worker,
  request: unknown,
  {
    move = [],
    signal,
    longest,
    broken,
    slow,
  }: { move?: Transferable[]; signal?: AbortSignal; longest: number; broken: string; slow: string },
) {
  return new Promise<Reply>((resolve, reject) => {
    const worker = new Kind()
    const end = (finish: () => void) => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', stop)
      worker.terminate()
      finish()
    }
    const stop = () => end(() => reject(new DOMException('Stopped', 'AbortError')))
    const timer = setTimeout(() => end(() => reject(new Error(slow))), longest)
    signal?.addEventListener('abort', stop)
    if (signal?.aborted) return stop()
    worker.onmessage = ({ data }: MessageEvent<Reply>) => end(() => resolve(data))
    worker.onerror = (event) => {
      event.preventDefault()
      end(() => reject(new Error(broken)))
    }
    worker.postMessage(request, move)
  })
}
