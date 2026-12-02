import { useState } from "react";

// Reconcile pristine fields during render, before an input can receive a keystroke.
// Dirty values survive snapshots, and acknowledgements never replace newer typing.
export function useDraftField<T extends string | null>(remote: T) {
  const [state, setState] = useState({ seen: remote, baseline: remote, value: remote });
  let current = state;
  if (state.seen !== remote) {
    current = {
      seen: remote,
      baseline: remote,
      value: state.value === state.baseline ? remote : state.value,
    };
    setState(current);
  }
  return {
    value: current.value,
    dirty: current.value !== current.baseline,
    set: (value: T) => setState((s) => ({ ...s, value })),
    accept: (baseline: T) => setState((s) => ({ ...s, baseline })),
  };
}
