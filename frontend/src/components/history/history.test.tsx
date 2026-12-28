import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import type { ImageEntry, TranscriptionEntry } from "@/api/types"
import { CopyButton } from "./copy-button"
import { HistoryPanel } from "./history-panel"
import { ImagesTable } from "./images-table"
import { OpenImageButton } from "./open-image-button"
import { TranscriptionsTable } from "./transcriptions-table"

let transcriptions: TranscriptionEntry[] = []
let images: ImageEntry[] = []
let loading = false
const imageBlobUrl = vi.fn()
const deleteImage = vi.fn()
const purgeImages = vi.fn()
const refresh = vi.fn()
const setHistoryTab = vi.fn()
let historyTab = "transcriptions"
vi.mock("@/hooks/use-history", () => ({
  useTranscriptions: () => ({ data: transcriptions, loading }),
  useImages: () => ({ data: images, loading, refresh }),
}))
vi.mock("@/context/auth-context", () => ({ useAuth: () => ({ client: { imageBlobUrl, deleteImage, purgeImages } }) }))
vi.mock("@/context/ui-context", () => ({ useUi: () => ({ historyTab, setHistoryTab }) }))

const tr = (o: Partial<TranscriptionEntry> = {}): TranscriptionEntry =>
  ({ ts: 1_700_000_000, client: "1.2.3.4", file: "a.wav", ok: true, language: "pl", audio_s: 2.5, took_s: 0.4, queued_s: 0, text: "dzień dobry", ...o })
const img = (o: Partial<ImageEntry> = {}): ImageEntry =>
  ({ ts: 1_700_000_000, client: "1.2.3.4", ok: true, model: "flux", prompt: "red fox", size: "512x512", n: 1, seed: 42, took_s: 61.2, files: [], ...o })

beforeEach(() => { vi.clearAllMocks(); transcriptions = []; images = []; loading = false; historyTab = "transcriptions" })

describe("CopyButton", () => {
  it("copies the text and flashes 'Copied'", async () => {
    const user = userEvent.setup()
    render(<CopyButton text="hello" />)
    await user.click(screen.getByRole("button", { name: "Copy" }))
    expect(await navigator.clipboard.readText()).toBe("hello")
    expect(screen.getByRole("button", { name: "Copied" })).toBeTruthy()
  })
})

describe("OpenImageButton", () => {
  it("opens the image in a new tab through an authenticated blob URL", async () => {
    imageBlobUrl.mockResolvedValue("blob:abc")
    const open = vi.spyOn(window, "open").mockImplementation(() => null)
    render(<OpenImageButton name="a.png" />)
    await userEvent.click(screen.getByRole("button", { name: "Open" }))
    await waitFor(() => expect(open).toHaveBeenCalledWith("blob:abc", "_blank"))
    expect(imageBlobUrl).toHaveBeenCalledWith("a.png")
    open.mockRestore()
  })

  it("disables itself as 'Missing' when the file is gone", async () => {
    imageBlobUrl.mockRejectedValue(new Error("image missing"))
    render(<OpenImageButton name="gone.png" />)
    await userEvent.click(screen.getByRole("button", { name: "Open" }))
    const b = await screen.findByRole("button", { name: "Missing" })
    expect((b as HTMLButtonElement).disabled).toBe(true)
  })
})

describe("TranscriptionsTable", () => {
  it("shows an empty and a loading state", () => {
    const { unmount } = render(<TranscriptionsTable />)
    expect(screen.getByText("No transcription requests yet.")).toBeTruthy()
    unmount()
    loading = true
    render(<TranscriptionsTable />)
    expect(screen.getByText("Loading...")).toBeTruthy()
  })

  it("renders a successful row", () => {
    transcriptions = [tr()]
    render(<TranscriptionsTable />)
    expect(screen.getByText("dzień dobry")).toBeTruthy()
    expect(screen.getByText("pl")).toBeTruthy()
    expect(screen.getByText("2.5 s")).toBeTruthy()
    expect(screen.getByText("0.4 s")).toBeTruthy()
    expect(screen.getByText("1 of 1 shown")).toBeTruthy()
    expect(screen.getByRole("button", { name: "Copy" })).toBeTruthy()
  })

  it("shows queue time only when it is noticeable", () => {
    transcriptions = [tr({ queued_s: 3.2, file: "q.wav" })]
    render(<TranscriptionsTable />)
    expect(screen.getByText("0.4 s (+3.2 queued)")).toBeTruthy()
  })

  it("renders a failed row in red with the error and no Copy", () => {
    transcriptions = [tr({ ok: false, error: "bad audio", text: undefined })]
    render(<TranscriptionsTable />)
    const cell = screen.getByText("Error: bad audio")
    expect(cell.className).toContain("text-destructive")
    expect(screen.queryByRole("button", { name: "Copy" })).toBeNull()
  })

  it("explains when text logging is off", () => {
    transcriptions = [tr({ text: null })]
    render(<TranscriptionsTable />)
    expect(screen.getByText("(text logging is off)")).toBeTruthy()
  })

  it("filters by text, file name and error", async () => {
    transcriptions = [tr({ text: "alpha", file: "one.wav" }), tr({ ts: 2, text: "beta", file: "two.wav" }),
                      tr({ ts: 3, ok: false, error: "kaboom", text: undefined, file: "three.wav" })]
    render(<TranscriptionsTable />)
    const box = screen.getByPlaceholderText("search text or file")
    await userEvent.type(box, "BETA")
    expect(screen.getByText("1 of 3 shown")).toBeTruthy()
    await userEvent.clear(box); await userEvent.type(box, "one.wav")
    expect(screen.getByText("alpha")).toBeTruthy()
    expect(screen.queryByText("beta")).toBeNull()
    await userEvent.clear(box); await userEvent.type(box, "kaboom")
    expect(screen.getByText("Error: kaboom")).toBeTruthy()
  })
})

describe("ImagesTable", () => {
  it("shows an empty state", () => {
    render(<ImagesTable />)
    expect(screen.getByText("No image requests yet.")).toBeTruthy()
  })

  it("renders a row with size, seed, time and an Open button per file", () => {
    images = [img({ n: 2, files: ["a.png", "b.png"] })]
    render(<ImagesTable />)
    expect(screen.getByText("red fox")).toBeTruthy()
    expect(screen.getByText("61.2 s")).toBeTruthy()
    expect(screen.getByText(/512x512 x2\s+seed 42/)).toBeTruthy()
    expect(screen.getAllByRole("button", { name: "Open" })).toHaveLength(2)
  })

  it("shows the steps, cfg and LoRAs of a request", () => {
    images = [img({ steps: 28, cfg: 5, loras: [{ name: "detail.safetensors", weight: 0.8 }] })]
    render(<ImagesTable />)
    expect(screen.getByText(/steps 28, cfg 5/)).toBeTruthy()
    expect(screen.getByText(/LoRA: detail.safetensors x0.8/)).toBeTruthy()
  })

  it("deletes one image and refreshes the list", async () => {
    deleteImage.mockResolvedValue(undefined)
    images = [img({ files: ["a.png", "b.png"] })]
    render(<ImagesTable />)
    await userEvent.click(screen.getByRole("button", { name: "Delete b.png" }))
    expect(deleteImage).toHaveBeenCalledWith("b.png")
    await waitFor(() => expect(refresh).toHaveBeenCalled())
  })

  it("keeps the list when a delete fails", async () => {
    deleteImage.mockRejectedValue(new Error("boom"))
    images = [img({ files: ["a.png"] })]
    render(<ImagesTable />)
    await userEvent.click(screen.getByRole("button", { name: "Delete a.png" }))
    await waitFor(() => expect(deleteImage).toHaveBeenCalled())
    expect(refresh).not.toHaveBeenCalled()
  })

  it("marks entries whose images were deleted", () => {
    images = [img({ files: [], deleted: ["a.png"] })]
    render(<ImagesTable />)
    expect(screen.getByText("1 deleted")).toBeTruthy()
  })

  it("deletes everything only after confirmation", async () => {
    purgeImages.mockResolvedValue({ deleted: 2 })
    render(<ImagesTable />)
    await userEvent.click(screen.getByRole("button", { name: "Delete all images" }))
    expect(purgeImages).not.toHaveBeenCalled()
    await userEvent.click(await screen.findByRole("button", { name: "Cancel" }))
    expect(purgeImages).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole("button", { name: "Delete all images" }))
    await userEvent.click(await screen.findByRole("button", { name: "Delete all" }))
    await waitFor(() => expect(purgeImages).toHaveBeenCalledWith("all"))
    await waitFor(() => expect(refresh).toHaveBeenCalled())
  })

  it("renders a failed generation with its error", () => {
    images = [img({ ok: false, error: "OOM", took_s: undefined })]
    render(<ImagesTable />)
    expect(screen.getByText(/Error: OOM/).className).toContain("text-destructive")
    expect(screen.getByText("-", { selector: "td" })).toBeTruthy()
  })

  it("filters by prompt or model", async () => {
    images = [img({ prompt: "red fox", model: "flux" }), img({ ts: 2, prompt: "blue sea", model: "juggernaut" })]
    render(<ImagesTable />)
    const box = screen.getByPlaceholderText("search prompt or model")
    await userEvent.type(box, "jugger")
    expect(screen.getByText("blue sea")).toBeTruthy()
    expect(screen.queryByText("red fox")).toBeNull()
    await userEvent.clear(box); await userEvent.type(box, "FOX")
    expect(screen.getByText("1 of 2 shown")).toBeTruthy()
  })
})

describe("HistoryPanel", () => {
  it("shows the selected tab and switches", async () => {
    render(<HistoryPanel />)
    expect(screen.getByPlaceholderText("search text or file")).toBeTruthy()
    await userEvent.click(screen.getByRole("tab", { name: "images" }))
    expect(setHistoryTab).toHaveBeenCalledWith("images")
  })
})
