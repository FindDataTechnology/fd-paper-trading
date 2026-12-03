import { beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import Dashboard from "./Dashboard";
import { renderWithProviders } from "../test-utils";
import { useUI } from "../store/ui";

const mocks = vi.hoisted(() => ({
  summary: vi.fn(),
  positions: vi.fn(),
  mutate: vi.fn(),
}));

vi.mock("../api/client", () => ({
  api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() },
  apiErrorMessage: () => "Request failed",
}));

vi.mock("../api/hooks", () => ({
  useAccountSummary: () => ({ data: mocks.summary() }),
  usePositions: () => ({ data: mocks.positions() }),
  useDeposit: () => ({ mutate: mocks.mutate, error: null, isPending: false }),
  useResetAccount: () => ({ mutate: mocks.mutate, error: null, isPending: false }),
}));

vi.mock("../realtime/useRealtime", () => ({
  useRealtime: (selector: (s: { quotes: Record<string, unknown> }) => unknown) =>
    selector({ quotes: {} }),
}));

vi.mock("../components/PositionsTable", () => ({ default: () => null }));
vi.mock("../components/Watchlist", () => ({ default: () => null }));
vi.mock("../components/OrderPanel", () => ({ default: () => null }));
vi.mock("../components/PriceChart", () => ({ default: () => null }));
vi.mock("../components/DailyPnl", () => ({ default: () => null }));

const baseSummary = {
  id: "acc1",
  name: "acct",
  venue: "PAPER",
  currency: "USD",
  cash_balance: "100000.00",
  equity: "100000.00",
  open_positions: 1,
  open_orders: 0,
  created_at: "",
  equity_by_currency: {} as Record<string, string>,
  multi_currency: false,
};

beforeEach(() => {
  mocks.summary.mockReset();
  mocks.positions.mockReset();
  mocks.mutate.mockReset();
  useUI.setState({ activeAccountId: "acc1" });
});

describe("Dashboard equity", () => {
  it("renders per-currency buckets and no single total when multi_currency", async () => {
    mocks.summary.mockReturnValue({
      ...baseSummary,
      multi_currency: true,
      equity_by_currency: { USD: "101000.00", CNY: "7200.00" },
    });
    // A USD cash account holding a CNY-quoted position. The old code summed
    // 100000 + 1000*7.20 into one "Equity (indicative)" total (107,200.00),
    // fabricating an FX rate.
    mocks.positions.mockReturnValue([
      {
        id: "p1",
        instrument_id: "600000.SIM",
        symbol: "600000",
        asset_class: "cn_equity",
        quote_currency: "CNY",
        settlement_rule: "T+1",
        quantity: "1000",
        avg_price: "7.20",
        realized_pnl: "0",
      },
    ]);

    renderWithProviders(<Dashboard />);

    await waitFor(() => expect(screen.getByText("Equity (USD)")).toBeInTheDocument());
    expect(screen.getByText("Equity (CNY)")).toBeInTheDocument();
    expect(screen.getByText("101,000.00")).toBeInTheDocument();
    expect(screen.getByText("7,200.00")).toBeInTheDocument();
    expect(screen.queryByText("Equity (indicative)")).toBeNull();
    expect(screen.queryByText("107,200.00")).toBeNull();
  });

  it("keeps the single indicative total for a single-currency account", async () => {
    mocks.summary.mockReturnValue({
      ...baseSummary,
      equity_by_currency: { USD: "100000.00" },
    });
    mocks.positions.mockReturnValue([]);

    renderWithProviders(<Dashboard />);

    await waitFor(() => expect(screen.getByText("Equity (indicative)")).toBeInTheDocument());
    expect(screen.getAllByText("100,000.00").length).toBeGreaterThan(0);
  });
});
