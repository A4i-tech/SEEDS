import { TextDecoder, TextEncoder } from "util";
import { readSse } from "../../src/services/sseStream";

global.TextDecoder = TextDecoder;

it("emits data lines across chunk splits and skips keepalives", async () => {
  const chunks = [": keepalive\n\nda", "ta: {\"a\":1}\n", "\ndata: 2\n\ndata: partial"];
  const read = jest.fn(async () =>
    chunks.length ? { done: false, value: new TextEncoder().encode(chunks.shift()) } : { done: true }
  );
  global.fetch = jest.fn(async () => ({ ok: true, body: { getReader: () => ({ read }) } }));
  const onMessage = jest.fn();

  await expect(readSse("/s", { Authorization: "Bearer t" }, onMessage)).rejects.toThrow("Stream closed");
  expect(onMessage.mock.calls).toEqual([["{\"a\":1}"], ["2"]]);
});
