import { useState, useEffect } from "react";
import { Minus, Plus } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "./button";

interface NumberInputProps {
  value: number;
  onChange: (value: number) => void;
  min?: number;
  max?: number;
  step?: number;
  className?: string;
  disabled?: boolean;
  id?: string;
}

export function NumberInput({
  value,
  onChange,
  min = 0,
  max = Infinity,
  step = 1,
  className,
  disabled = false,
  id,
}: NumberInputProps) {
  const [inputValue, setInputValue] = useState(String(value));

  useEffect(() => {
    setInputValue(String(value));
  }, [value]);

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const raw = e.target.value;
    setInputValue(raw);
    const num = parseFloat(raw);
    if (!isNaN(num)) {
      onChange(Math.min(max, Math.max(min, num)));
    }
  }

  function handleBlur() {
    const num = parseFloat(inputValue);
    if (isNaN(num)) {
      setInputValue(String(value));
    } else {
      const clamped = Math.min(max, Math.max(min, num));
      onChange(clamped);
      setInputValue(String(clamped));
    }
  }

  function increment() {
    const next = Math.min(max, value + step);
    onChange(next);
  }

  function decrement() {
    const next = Math.max(min, value - step);
    onChange(next);
  }

  return (
    <div className={cn("flex items-center gap-1", className)}>
      <Button
        type="button"
        variant="outline"
        size="icon"
        className="h-[44px] w-[44px] shrink-0 sm:h-8 sm:w-8"
        onClick={decrement}
        disabled={disabled || value <= min}
        aria-label="减少"
      >
        <Minus className="h-3 w-3" />
      </Button>
      <input
        id={id}
        type="text"
        inputMode="decimal"
        value={inputValue}
        onChange={handleChange}
        onBlur={handleBlur}
        disabled={disabled}
        className="h-[44px] w-16 rounded-md border border-input bg-background px-2 text-center text-sm outline-none focus:border-ring focus:ring-1 focus:ring-ring sm:h-8"
      />
      <Button
        type="button"
        variant="outline"
        size="icon"
        className="h-[44px] w-[44px] shrink-0 sm:h-8 sm:w-8"
        onClick={increment}
        disabled={disabled || value >= max}
        aria-label="增加"
      >
        <Plus className="h-3 w-3" />
      </Button>
    </div>
  );
}
