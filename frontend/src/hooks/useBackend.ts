import { useEffect, useRef, useState } from 'react';
import type { BackendMessage } from '../types';

/**
 * Stable WebSocket client hook.
 *
 * - Connects to ``ws://127.0.0.1:8765/ws`` by default.
 * - Reconnects with exponential backoff (capped at 10s) if the socket drops.
 * - Surfaces both the latest decoded message and a boolean ``online`` flag so
 *   the header bar can dim itself when the backend is unreachable.
 */
export function useBackend(url = 'ws://127.0.0.1:8766/ws') {
  const [message, setMessage] = useState<BackendMessage | null>(null);
  const [online, setOnline] = useState(false);
  const retryRef = useRef(0);

  useEffect(() => {
    let cancelled = false;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;

    const connect = () => {
      if (cancelled) return;
      ws = new WebSocket(url);
      ws.onopen = () => {
        retryRef.current = 0;
        setOnline(true);
      };
      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as BackendMessage;
          setMessage(parsed);
        } catch (err) {
          // Drop malformed payloads silently — the backend won't emit them.
          console.warn('bad ws payload', err);
        }
      };
      ws.onclose = () => {
        setOnline(false);
        if (cancelled) return;
        const delay = Math.min(10000, 500 * 2 ** retryRef.current++);
        retryTimer = setTimeout(connect, delay);
      };
      ws.onerror = () => ws?.close();
    };

    connect();
    return () => {
      cancelled = true;
      if (retryTimer) clearTimeout(retryTimer);
      ws?.close();
    };
  }, [url]);

  return { message, online };
}
