import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { NumberInput } from "../components/ui/number-input";

describe("NumberInput", () => {
  it("keeps mobile controls at accessible touch targets and desktop controls compact", () => {
    render(<NumberInput value={5} onChange={vi.fn()} id="limit" />);

    expect(screen.getByRole("button", { name: "减少" })).toHaveClass(
      "h-[44px]",
      "w-[44px]",
      "sm:h-8",
      "sm:w-8",
    );
    expect(screen.getByRole("button", { name: "增加" })).toHaveClass(
      "h-[44px]",
      "w-[44px]",
      "sm:h-8",
      "sm:w-8",
    );
    expect(screen.getByRole("textbox")).toHaveClass("h-[44px]", "sm:h-8");
  });
});
