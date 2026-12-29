/** Talking to the app's API. Every request and reply goes through `request`. */

export class ApiError extends Error {
  status: number
  messages: string[]
  details: Record<string, unknown>

  constructor(status: number, reply: Record<string, unknown>) {
    const text = typeof reply.error === 'string' ? reply.error : 'Something went wrong in the app.'
    super(text)
    this.name = 'ApiError'
    this.status = status
    this.messages = Array.isArray(reply.errors) && reply.errors.length ? (reply.errors as string[]) : [text]
    this.details = reply
  }
}

/** A list is sent as one parameter for each of its values. */
type Query = Record<string, string | number | string[] | null | undefined>

export function apiUrl(path: string, query: Query = {}) {
  const parameters = new URLSearchParams()
  for (const [name, value] of Object.entries(query)) {
    if (Array.isArray(value)) value.forEach((item) => parameters.append(name, item))
    else if (value !== undefined && value !== null && value !== '') parameters.set(name, String(value))
  }
  const text = parameters.toString()
  return `/api/${path}${text ? `?${text}` : ''}`
}

const signedOutListeners = new Set<() => void>()

/** Calls the listener when a reply says that the session has ended. */
export function onSignedOut(listener: () => void) {
  signedOutListeners.add(listener)
  return () => {
    signedOutListeners.delete(listener)
  }
}

interface Options {
  method?: string
  query?: Query
  body?: unknown
  signal?: AbortSignal
}

/** Sends a request and returns the reply as it is, for files. */
export async function requestFile(path: string, { method = 'GET', query, body, signal }: Options) {
  const headers: Record<string, string> = {}
  if (method !== 'GET') headers['X-Inventory'] = '1'
  let content: BodyInit | undefined
  if (body instanceof FormData || body instanceof Blob) {
    // A file is sent as it is, without loading it into memory.
    content = body
  } else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    content = JSON.stringify(body)
  }
  let response: Response
  try {
    response = await fetch(apiUrl(path, query), { method, headers, body: content, signal, credentials: 'same-origin' })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, { error: 'The app does not answer. Check that it is still running, then try again.' })
  }
  if (response.ok) return response
  const reply = await response.json().catch(() => ({}))
  if (response.status === 401) signedOutListeners.forEach((listener) => listener())
  throw new ApiError(response.status, reply)
}

export async function request<Reply>(path: string, options: Options = {}): Promise<Reply> {
  return (await requestFile(path, options)).json()
}

/** Asks for a file and saves it like any other download. */
export async function downloadFile(path: string, body: unknown) {
  const response = await requestFile(path, { method: 'POST', body })
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const encoded = /filename\*=UTF-8''([^;]+)/.exec(disposition)?.[1]
  const name = encoded ? decodeURIComponent(encoded) : (/filename="?([^";]+)"?/.exec(disposition)?.[1] ?? 'download')
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = name
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 10_000)
  return name
}

export function errorMessages(error: unknown): string[] {
  if (error instanceof ApiError) return error.messages
  return [error instanceof Error ? error.message : String(error)]
}
