import { render, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { HistoryToolbar } from "./history-toolbar"

describe("HistoryToolbar", () => {
  const mockOnFilter = vi.fn()
  const mockOnLimit = vi.fn()

  beforeEach(() => {
    mockOnFilter.mockClear()
    mockOnLimit.mockClear()
  })

  it("renders info and placeholder", () => {
    render(
      <HistoryToolbar
        info="Test info"
        placeholder="Test placeholder"
        filter=""
        onFilter={mockOnFilter}
        limit={50}
        onLimit={mockOnLimit}
      />
    )

    expect(screen.getByText("Test info")).toBeTruthy()
    expect(screen.getByPlaceholderText("Test placeholder")).toBeTruthy()
  })

  it("typing in the input calls onFilter", async () => {
    const user = userEvent.setup()
    render(
      <HistoryToolbar
        info="Test info"
        placeholder="Test placeholder"
        filter=""
        onFilter={mockOnFilter}
        limit={50}
        onLimit={mockOnLimit}
      />
    )

    const input = screen.getByPlaceholderText("Test placeholder")
    await user.type(input, "ab")

    // controlled input with filter="" -> each keystroke reports a single char
    expect(mockOnFilter).toHaveBeenNthCalledWith(1, "a")
    expect(mockOnFilter).toHaveBeenNthCalledWith(2, "b")
  })

  it("opening the Select and clicking option '50' calls onLimit(50)", async () => {
    const user = userEvent.setup()
    render(
      <HistoryToolbar
        info="Test info"
        placeholder="Test placeholder"
        filter=""
        onFilter={mockOnFilter}
        limit={20}
        onLimit={mockOnLimit}
      />
    )

    const selectTrigger = screen.getByRole("combobox")
    await user.click(selectTrigger)

    const option = await screen.findByRole("option", { name: "50" })
    await user.click(option)

    expect(mockOnLimit).toHaveBeenCalledWith(50)
  })
})
