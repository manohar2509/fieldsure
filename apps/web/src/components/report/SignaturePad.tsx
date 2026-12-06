import { useEffect, useRef } from "react";

// A small drawing box for the customer's signature. It reports a PNG data URL, or null when the
// box is empty. Pointer events cover finger, pen and mouse.
export function SignaturePad({
  label,
  clearLabel,
  onChange,
}: {
  label: string;
  clearLabel: string;
  onChange(dataUrl: string | null): void;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const drawing = useRef(false);
  const inked = useRef(false);

  useEffect(() => {
    const ctx = canvas.current?.getContext?.("2d");
    if (ctx) {
      ctx.lineWidth = 2;
      ctx.lineCap = "round";
      ctx.strokeStyle = "#111";
    }
  }, []);

  function point(event: React.PointerEvent<HTMLCanvasElement>) {
    const box = event.currentTarget.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  }

  function start(event: React.PointerEvent<HTMLCanvasElement>) {
    drawing.current = true;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    const ctx = event.currentTarget.getContext?.("2d");
    const { x, y } = point(event);
    ctx?.beginPath();
    ctx?.moveTo(x, y);
  }

  function move(event: React.PointerEvent<HTMLCanvasElement>) {
    if (!drawing.current) return;
    const ctx = event.currentTarget.getContext?.("2d");
    const { x, y } = point(event);
    ctx?.lineTo(x, y);
    ctx?.stroke();
    inked.current = true;
  }

  function end(event: React.PointerEvent<HTMLCanvasElement>) {
    if (!drawing.current) return;
    drawing.current = false;
    if (inked.current) onChange(event.currentTarget.toDataURL?.("image/png") ?? null);
  }

  function clear() {
    const el = canvas.current;
    el?.getContext?.("2d")?.clearRect(0, 0, el.width, el.height);
    inked.current = false;
    onChange(null);
  }

  return (
    <div className="signature-pad">
      <canvas
        ref={canvas}
        width={320}
        height={120}
        aria-label={label}
        onPointerDown={start}
        onPointerMove={move}
        onPointerUp={end}
        onPointerLeave={end}
      />
      <button type="button" className="sm" onClick={clear}>
        {clearLabel}
      </button>
    </div>
  );
}
