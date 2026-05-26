import React from 'react';
import type { OpponentEntry } from '../types';

/** Compact list of last-known opponent boards. */
export function OpponentList({ opponents }: { opponents: OpponentEntry[] }) {
  if (opponents.length === 0) {
    return <div style={emptyStyle}>未记录到对手阵容</div>;
  }
  return (
    <div style={listStyle}>
      <div style={titleStyle}>最近对手阵容</div>
      {opponents.map((o) => (
        <div key={o.player_id} style={itemStyle}>
          <div style={headerStyle}>
            <span>{o.hero_id || o.player_id}</span>
            <span style={turnStyle}>T{o.last_seen_turn}</span>
          </div>
          <div style={boardStyle}>{o.board_summary || '—'}</div>
        </div>
      ))}
    </div>
  );
}

const listStyle: React.CSSProperties = {
  background: 'rgba(0,0,0,0.55)',
  borderRadius: 10,
  padding: 8,
  marginBottom: 8,
  maxHeight: 180,
  overflowY: 'auto',
};
const titleStyle: React.CSSProperties = {
  fontSize: 12,
  color: '#aaa',
  margin: '4px 6px',
};
const itemStyle: React.CSSProperties = {
  padding: '6px 8px',
  marginBottom: 4,
  borderRadius: 6,
  background: 'rgba(255,255,255,0.04)',
};
const headerStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  fontSize: 12,
  color: '#ddd',
};
const turnStyle: React.CSSProperties = {
  fontSize: 11,
  color: '#888',
};
const boardStyle: React.CSSProperties = {
  fontSize: 11,
  color: '#aaa',
  marginTop: 2,
  whiteSpace: 'nowrap',
  overflow: 'hidden',
  textOverflow: 'ellipsis',
};
const emptyStyle: React.CSSProperties = {
  background: 'rgba(0,0,0,0.55)',
  borderRadius: 10,
  padding: 12,
  marginBottom: 8,
  fontSize: 12,
  color: '#888',
  textAlign: 'center',
};
