// Strongly-typed message envelopes the backend sends over the WebSocket.
// These mirror the Pydantic models in ``hsbg.ws_server.server``.

export interface StatusPayload {
  build: number | null;
  meta_week: string | null;
  last_synced_at: string | null;
  online: boolean;
}

export interface BattlePrediction {
  win: number;
  tie: number;
  loss: number;
  lethal_rate: number;
  avg_damage_dealt: number;
  avg_damage_taken: number;
}

export interface Suggestion {
  priority: 'high' | 'med' | 'low';
  text: string;
  kind: 'buy' | 'sell' | 'triple' | 'upgrade' | 'reroll' | 'freeze' | 'hero';
  target_card_id: string | null;
  score: number;
}

export interface OpponentEntry {
  player_id: string;
  hero_id: string;
  last_seen_turn: number;
  /** Stringified summary, e.g. "3/3 鬼灵食尸鬼 · 2/4 Murloc Tidehunter". */
  board_summary: string;
}

export type BackendMessage =
  | { type: 'status'; payload: StatusPayload; ts: string }
  | { type: 'battle_prediction'; payload: BattlePrediction; ts: string }
  | { type: 'advice'; payload: { suggestions: Suggestion[] }; ts: string }
  | { type: 'opponents'; payload: { opponents: OpponentEntry[] }; ts: string };
