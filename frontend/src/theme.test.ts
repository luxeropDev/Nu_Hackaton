import { afterEach, describe, expect, it, vi } from "vitest";

const store = new Map<string, string>();
const root = { dataset: {} as Record<string, string>, style: {} as Record<string, string> };
vi.stubGlobal("localStorage", {
  getItem: (key: string) => store.get(key) ?? null,
  setItem: (key: string, value: string) => store.set(key, value),
});
vi.stubGlobal("window", { matchMedia: () => ({ matches: false }) });
vi.stubGlobal("document", { documentElement: root });
const { applyTheme, initialTheme } = await import("./theme");

afterEach(() => store.clear());
describe("theme preferences", () => {
  it("persists and applies an explicit theme", () => {
    applyTheme("dark");
    expect(root.dataset.theme).toBe("dark");
    expect(store.get("audioprotocol-theme")).toBe("dark");
  });
  it("restores the saved theme after reload", () => {
    store.set("audioprotocol-theme", "dark");
    expect(initialTheme()).toBe("dark");
  });
});
