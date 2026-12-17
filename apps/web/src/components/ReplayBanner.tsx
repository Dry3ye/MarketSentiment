import { useStore } from "../store";

// Prominent banner when running in replay (no real keys). Always visible so the
// user knows the numbers are simulated. Hidden entirely in live mode.
export function ReplayBanner() {
  const replay = useStore((s) => s.replay);
  if (!replay) return null;
  return (
    <div className="bg-amber-500 text-black font-semibold text-center py-1.5 px-4 text-sm flex items-center justify-center gap-3">
      <span className="rounded bg-black/20 px-2 py-0.5 tracking-wide">REPLAY MODE</span>
      <span>Simulated data · controllable clock · no live keys in use</span>
    </div>
  );
}
