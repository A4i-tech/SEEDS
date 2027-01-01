// Rejects when the stream ends or fails; EventSource reported both through onerror.
export const readSse = async (url, headers, onMessage, signal) => {
  const response = await fetch(url, { headers, signal });
  if (!response.ok) throw new Error(`Stream failed with status ${response.status}`);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) throw new Error("Stream closed");
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop();
    for (const frame of frames) {
      const data = frame
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trim());
      if (data.length) onMessage(data.join("\n"));
    }
  }
};
