import { ApiClient, ApiError } from "./client"

const reply = (status: number, body: unknown = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } })

let fetchMock: ReturnType<typeof vi.fn>
beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal("fetch", fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

const sentHeaders = () => fetchMock.mock.calls[0][1].headers as Headers

describe("ApiClient", () => {
  it("sends the bearer token only when a key is set", async () => {
    fetchMock.mockResolvedValue(reply(200, {}))
    await new ApiClient("s3cret").status()
    expect(sentHeaders().get("Authorization")).toBe("Bearer s3cret")
    fetchMock.mockClear()
    await new ApiClient("").status()
    expect(sentHeaders().has("Authorization")).toBe(false)
  })

  it("unwraps history entries and passes n in the query", async () => {
    fetchMock.mockResolvedValue(reply(200, { entries: [{ ts: 1 }] }))
    expect(await new ApiClient("").transcriptions(25)).toEqual([{ ts: 1 }])
    expect(fetchMock.mock.calls[0][0]).toBe("/logs/whisper?n=25")
  })

  it("returns log lines for the chosen log", async () => {
    fetchMock.mockResolvedValue(reply(200, { lines: ["a", "b"] }))
    expect(await new ApiClient("").logTail("comfyui", 10)).toEqual(["a", "b"])
    expect(fetchMock.mock.calls[0][0]).toBe("/logs/comfyui/tail?n=10")
  })

  it("posts the unload target as JSON", async () => {
    fetchMock.mockResolvedValue(reply(200, { unloaded: ["whisper"] }))
    expect(await new ApiClient("").unload("whisper")).toEqual({ unloaded: ["whisper"] })
    const [path, init] = fetchMock.mock.calls[0]
    expect([path, init.method, init.body]).toEqual(["/unload", "POST", '{"target":"whisper"}'])
    expect(sentHeaders().get("Content-Type")).toBe("application/json")
  })

  it("deletes an image by encoded name and treats 404 as done", async () => {
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }))
    await new ApiClient("k").deleteImage("a b.png")
    const [path, init] = fetchMock.mock.calls[0]
    expect([path, init.method]).toEqual(["/v1/images/files/a%20b.png", "DELETE"])
    fetchMock.mockResolvedValue(reply(404, { detail: "not found" }))
    await expect(new ApiClient("").deleteImage("gone.png")).resolves.toBeUndefined()
    fetchMock.mockResolvedValue(reply(500, { detail: "disk error" }))
    await expect(new ApiClient("").deleteImage("a.png")).rejects.toMatchObject({ status: 500, message: "disk error" })
  })

  it("purges with confirm set", async () => {
    fetchMock.mockResolvedValue(reply(200, { deleted: 3 }))
    expect(await new ApiClient("").purgeImages("all")).toEqual({ deleted: 3 })
    const [path, init] = fetchMock.mock.calls[0]
    expect([path, init.method, init.body]).toEqual(["/v1/images/purge", "POST", '{"kind":"all","confirm":true}'])
  })

  it("on 401 calls onUnauthorized and explains why", async () => {
    fetchMock.mockResolvedValue(reply(401, { detail: "invalid or missing API key" }))
    const onUnauthorized = vi.fn()
    await expect(new ApiClient("bad", onUnauthorized).status()).rejects.toMatchObject({ status: 401, message: "Invalid API key" })
    expect(onUnauthorized).toHaveBeenCalledOnce()
    await expect(new ApiClient("", onUnauthorized).status()).rejects.toMatchObject({ message: "API key required" })
  })

  it("surfaces the server's detail for other errors", async () => {
    fetchMock.mockResolvedValue(reply(409, { detail: "a request is being processed" }))
    const err = await new ApiClient("").unload("all").catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect([err.status, err.message]).toEqual([409, "a request is being processed"])
  })

  it("falls back to the status text when the body is not JSON", async () => {
    fetchMock.mockResolvedValue(new Response("boom", { status: 502, statusText: "Bad Gateway" }))
    await expect(new ApiClient("").status()).rejects.toMatchObject({ status: 502, message: "Bad Gateway" })
  })

  it("fetches images with the key and returns an object URL", async () => {
    fetchMock.mockResolvedValue(new Response("png", { status: 200 }))
    const create = vi.fn(() => "blob:img")
    vi.stubGlobal("URL", { createObjectURL: create })
    expect(await new ApiClient("k").imageBlobUrl("a b.png")).toBe("blob:img")
    expect(fetchMock.mock.calls[0][0]).toBe("/v1/images/files/a%20b.png")
    expect(sentHeaders().get("Authorization")).toBe("Bearer k")
  })

  it("reports a missing image", async () => {
    fetchMock.mockResolvedValue(new Response("", { status: 404 }))
    await expect(new ApiClient("").imageBlobUrl("x.png")).rejects.toMatchObject({ status: 404, message: "image missing" })
  })
})
