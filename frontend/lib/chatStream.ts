export type Preview = { columns: string[]; rows: unknown[][] };
export type PreviewHandler = (preview: Preview | null) => void;

// POST carries the question and auth headers, so we use fetch instead of EventSource.
export async function readChat(res: Response, preview: PreviewHandler) {
  if (!res.headers.get('content-type')?.includes('text/event-stream')) {
    return res.json();
  }
  if (!res.ok || !res.body) throw new Error('Chat stream unavailable');
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = '';
  let rows: unknown[][] = [];
  try {
    while (true) {
      const chunk = await reader.read();
      if (chunk.done) throw new Error('Chat stream ended before the final result');
      pending += chunk.value;
      const frames = pending.split(/\r?\n\r?\n/);
      pending = frames.pop()!;
      for (const frame of frames) {
        const lines = frame.split(/\r?\n/);
        const event = lines.find(line => line.startsWith('event:'))?.slice(6).trim();
        const data = lines.filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).trimStart()).join('\n');
        if (!data) continue; // SSE comments and keepalives
        const value = JSON.parse(data);
        if (event === 'reset') {
          rows = [];
          preview(null);
        } else if (event === 'rows') {
          rows = rows.concat(value.rows);
          preview({ columns: value.columns, rows });
        } else if (event === 'result' || event === 'error') {
          return value;
        }
      }
    }
  } finally {
    preview(null);
    await reader.cancel().catch(() => {});
  }
}
