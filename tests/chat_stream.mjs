// Run with Node 24+ using node --test tests/chat_stream.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readChat } from '../frontend/lib/chatStream.ts';

function stream(frames) {
  const bytes = new TextEncoder().encode(': connected\n\n' + frames.map(([type, data]) =>
    'event: ' + type + '\r\ndata: ' + JSON.stringify(data) + '\r\n\r\n').join(''));
  return new Response(new ReadableStream({
    start(controller) {
      for (const byte of bytes) controller.enqueue(Uint8Array.of(byte));
      controller.close();
    }
  }), {headers: {'content-type': 'text/event-stream'}});
}
const batch = text => ['rows', {columns: ['name'], rows: [[text]]}];

test('preserves split UTF-8, accumulates batches and replaces a retried preview', async () => {
  const seen = [];
  const response = stream([batch('₹'), batch('two'), ['reset', {}], batch('fixed'), ['result', {ok:true}]]);
  assert.deepEqual(await readChat(response, p => seen.push(p?.rows ?? null)), {ok:true});
  assert.deepEqual(seen, [[['₹']], [['₹'], ['two']], null, [['fixed']], null]);
});
test('interrupted response clears the table and rejects partial results', async () => {
  const seen = [];
  await assert.rejects(readChat(stream([batch('a')]), p => seen.push(p)), /ended/);
  assert.equal(seen.at(-1), null);
});
test('handles error events and legacy JSON responses', async () => {
  assert.deepEqual(await readChat(stream([['error', {error:'failed'}]]), () => {}), {error:'failed'});
  assert.deepEqual(await readChat(Response.json({ok:true}), () => {}), {ok:true});
});
