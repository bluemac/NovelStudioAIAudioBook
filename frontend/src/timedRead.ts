/** Bound read-only requests without timing out mutations whose result is uncertain. */
export class ReadTimeoutError extends Error {
  constructor() { super('Request timed out'); this.name = 'ReadTimeoutError'; }
}

export async function timedRead(input: string, timeoutMs = 15000, signal?: AbortSignal, readOnlyPost?: {body:string;headers:Record<string,string>}): Promise<{response: Response; data: unknown}> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  let cancel = () => {};
  try {
    if (signal?.aborted) throw new DOMException('Request cancelled', 'AbortError');
    const deadline = new Promise<never>((_resolve, reject) => {
      cancel = () => { reject(new DOMException('Request cancelled', 'AbortError')); controller.abort(); };
      signal?.addEventListener('abort', cancel, {once: true});
      timer = setTimeout(() => { reject(new ReadTimeoutError()); controller.abort(); }, timeoutMs);
    });
    const request = (async () => {
      const response = await fetch(input, {signal: controller.signal,cache:'no-store',...(readOnlyPost?{method:'POST',...readOnlyPost}:{})});
      const data: unknown = response.status === 204 ? null : response.ok
        ? await response.json()
        : await response.json().catch(() => ({detail: response.statusText || 'Request failed'}));
      return {response, data};
    })();
    return await Promise.race([request, deadline]);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener('abort', cancel);
  }
}
