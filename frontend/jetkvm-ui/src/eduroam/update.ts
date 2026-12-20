export const catalogFeed =
  "https://raw.githubusercontent.com/zzxzzk115/jetkvm-mini/eduroam-feed/latest.jkc";
const limit = 0x98000;

async function download() {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), 30000);
  try {
    const response = await fetch(catalogFeed, {
      credentials: "omit",
      referrerPolicy: "no-referrer",
      cache: "no-store",
      redirect: "error",
      signal: abort.signal,
    });
    if (!response.ok || !response.body || Number(response.headers.get("content-length")) > limit)
      throw Error();
    const stream = response.body.getReader();
    const bytes = new Uint8Array(limit);
    let used = 0;
    for (;;) {
      const { done, value } = await stream.read();
      if (done) return bytes.slice(0, used);
      if (value.length + used > limit) {
        await stream.cancel();
        throw Error();
      }
      bytes.set(value, used);
      used += value.length;
    }
  } finally {
    clearTimeout(timeout);
  }
}

export async function installCatalog(file?: File) {
  if (file && file.size > limit) throw Error("format");
  const bytes = file ? new Uint8Array(await file.arrayBuffer()) : await download();
  if (bytes.length <= 144 || new DataView(bytes.buffer).getUint32(0) !== 0x4a4b4335)
    throw Error("format");
  const result = await fetch("/device/eduroam-catalog", {
    method: "POST",
    mode: "same-origin",
    redirect: "error",
    credentials: "same-origin",
    headers: { "Content-Type": "application/octet-stream" },
    body: bytes,
  });
  if (result.status === 401 || result.status === 403) throw Error("login");
  const status = await result.text();
  if (!result.ok || !["updated", "current"].includes(status)) throw Error(status);
  return status;
}
