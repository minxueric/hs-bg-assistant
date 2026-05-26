import React, { useMemo } from 'react';
import { StatusBar } from './components/StatusBar';
import { WinRateBar } from './components/WinRateBar';
import { AdviceCard } from './components/AdviceCard';
import { OpponentList } from './components/OpponentList';
import { useBackend } from './hooks/useBackend';
import type {
  BattlePrediction,
  OpponentEntry,
  StatusPayload,
  Suggestion,
} from './types';

/**
 * Top-level overlay shell.
 *
 * We maintain a tiny piece of state per channel (status / prediction /
 * advice / opponents) so each section keeps showing its latest value even if
 * the backend doesn't refresh every channel on every tick.
 */
export function App() {
  const { message, online } = useBackend();

  const status = useChannel<StatusPayload>(message, 'status');
  const prediction = useChannel<BattlePrediction>(message, 'battle_prediction');
  const advice = useChannel<{ suggestions: Suggestion[] }>(message, 'advice');
  const opponents = useChannel<{ opponents: OpponentEntry[] }>(message, 'opponents');

  return (
    <div style={shellStyle}>
      <StatusBar status={status} online={online} />
      <WinRateBar stats={prediction} />
      <AdviceCard suggestions={advice?.suggestions ?? []} />
      <OpponentList opponents={opponents?.opponents ?? []} />
    </div>
  );
}

/**
 * Selects messages of a given ``type`` and remembers the last payload seen.
 * Implemented with ``useMemo`` over a tiny private cache keyed by message
 * identity so the latest non-null value for each channel survives unrelated
 * pushes from sibling channels.
 */
function useChannel<T>(
  msg: ReturnType<typeof useBackend>['message'],
  type: string,
): T | null {
  const cacheRef = React.useRef<Record<string, unknown>>({});
  return useMemo(() => {
    if (msg && msg.type === type) {
      cacheRef.current[type] = msg.payload;
    }
    return (cacheRef.current[type] as T | undefined) ?? null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [msg, type]);
}

const shellStyle: React.CSSProperties = {
  position: 'fixed',
  inset: 0,
  padding: 10,
  boxSizing: 'border-box',
};
