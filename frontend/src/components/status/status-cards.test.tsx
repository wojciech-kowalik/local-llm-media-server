import { render, screen } from "@testing-library/react"
import { makeStatus } from "@/test-utils"
import { GpuCard } from "./gpu-card"
import { ModelsCard } from "./models-card"
import { StateBadge } from "./state-badge"
import { StatusCards } from "./status-cards"
import { shortCpuName, SystemCard } from "./system-card"

let status: ReturnType<typeof makeStatus> | undefined
vi.mock("@/context/status-context", () => ({ useStatus: () => ({ status, refresh: vi.fn() }) }))

beforeEach(() => { status = makeStatus() })

describe("GpuCard", () => {
  it("shows name, memory, load and temperature", () => {
    render(<GpuCard />)
    expect(screen.getByText("RTX 3060")).toBeTruthy()
    expect(screen.getByText("3000 / 12000 MB")).toBeTruthy()
    expect(screen.getByText("42 % · 61 °C")).toBeTruthy()
  })

  it("says so when there is no GPU or no status yet", () => {
    status = makeStatus({ gpu: null })
    const { unmount } = render(<GpuCard />)
    expect(screen.getByText("No GPU detected")).toBeTruthy()
    expect(screen.getAllByText("-")).toHaveLength(2)
    unmount()
    status = undefined
    render(<GpuCard />)
    expect(screen.getByText("No GPU detected")).toBeTruthy()
  })
})

describe("ModelsCard", () => {
  it("shows model state, port, last model without its file extension and the image models", () => {
    render(<ModelsCard />)
    expect(screen.getByText("loaded")).toBeTruthy()
    expect(screen.getByText("running")).toBeTruthy()
    expect(screen.getByText(/large-v3 \(cuda\)/)).toBeTruthy()
    expect(screen.getByText(/:8189/)).toBeTruthy()
    expect(screen.getByText("flux1-dev")).toBeTruthy()
    expect(screen.getByText("flux, juggernaut")).toBeTruthy()
  })

  it("strips .gguf too and shows stopped/unloaded states", () => {
    status = makeStatus({
      whisper: { ...makeStatus().whisper, loaded: false },
      comfyui: { ...makeStatus().comfyui, running: false, last_model: "flux-q4.gguf" },
    })
    render(<ModelsCard />)
    expect(screen.getByText("unloaded")).toBeTruthy()
    expect(screen.getByText("stopped")).toBeTruthy()
    expect(screen.getByText("flux-q4")).toBeTruthy()
  })

  it("falls back to dashes while status is loading", () => {
    status = undefined
    render(<ModelsCard />)
    expect(screen.getAllByText("-")).toHaveLength(3)
  })

  it("lists the LoRAs of the last generation with their weights", () => {
    status = makeStatus({
      comfyui: { ...makeStatus().comfyui, last_loras: [{ name: "add-detail-xl.safetensors", weight: 0.8 }] },
    })
    render(<ModelsCard />)
    expect(screen.getByText("add-detail-xl (0.8)")).toBeTruthy()
  })
})

describe("StateBadge", () => {
  it("is green when on and muted when off", () => {
    const { rerender } = render(<StateBadge on onLabel="up" offLabel="down" />)
    expect(screen.getByText("up").className).toContain("text-green-600")
    rerender(<StateBadge on={false} onLabel="up" offLabel="down" />)
    expect(screen.getByText("down").className).toContain("text-muted-foreground")
    rerender(<StateBadge on={undefined} onLabel="up" offLabel="down" />)
    expect(screen.getByText("down")).toBeTruthy()
  })
})

describe("StatusCards", () => {
  it("renders the three cards", () => {
    render(<StatusCards />)
    for (const title of ["System", "GPU", "Models"]) expect(screen.getByText(title)).toBeTruthy()
  })
})

describe("SystemCard", () => {
  it("shows the CPU name with its vendor logo, RAM and CPU load", () => {
    render(<SystemCard />)
    expect(screen.getByText("AMD Ryzen 7 5700G")).toBeTruthy()
    expect(screen.getByAltText("AMD")).toBeTruthy()
    expect(screen.getByText("4000 / 32000 MB")).toBeTruthy()
    expect(screen.getByText("7 % · 16 threads")).toBeTruthy()
  })

  it("falls back without system info", () => {
    status = makeStatus({ system: null })
    render(<SystemCard />)
    expect(screen.getByText("No system info")).toBeTruthy()
    expect(screen.getAllByText("-")).toHaveLength(2)
  })
})

describe("shortCpuName", () => {
  it.each([
    ["AMD Ryzen 7 5700G with Radeon Graphics", "AMD Ryzen 7 5700G"],
    ["AMD Ryzen 9 7950X 16-Core Processor", "AMD Ryzen 9 7950X"],
    ["13th Gen Intel(R) Core(TM) i7-13700K", "Intel Core i7-13700K"],
    ["Intel(R) Xeon(R) CPU E5-2680 v4 @ 2.40GHz", "Intel Xeon"],
    ["CPU", "CPU"],
  ])("%s -> %s", (name, short) => {
    expect(shortCpuName(name)).toBe(short)
  })
})
