import React from 'react';
import type { Suggestion } from '../types';

const priorityColor: Record<Suggestion['priority'], string> = {
  high: '#ff9a3c',
  med: '#5b9df9',
  low: '#888',
};

/** Card list rendering ranked advice from the backend advisor. */
export function AdviceCard({ suggestions }: { suggestions: Suggestion[] }) {
  if (suggestions.length === 0) {
    return <div style={emptyStyle}>暂无建议</div>;
  }
  return (
    <div style={listStyle}>
      {suggestions.map((s, i) => (
        <div
          key={`${s.kind}-${s.target_card_id ?? i}`}
          style={{ ...itemStyle, borderLeftColor: priorityColor[s.priority] }}
        >
          <div style={kindStyle}>{kindLabel(s.kind)}</div>
          <div style={textStyle}>{s.text}</div>
        </div>
      ))}
    </div>
  );
}

function kindLabel(kind: Suggestion['kind']) {
  switch (kind) {
    case 'buy':
      return '购买';
    case 'sell':
      return '出售';
    case 'triple':
      return '三连';
    case 'upgrade':
      return '升本';
    case 'reroll':
      return '刷新';
    case 'freeze':
      return '冻结';
    case 'hero':
      return '英雄';
  }
}

const listStyle: React.CSSProperties = {
  background: 'rgba(0,0,0,0.55)',
  borderRadius: 10,
  padding: 8,
  marginBottom: 8,
  maxHeight: 240,
  overflowY: 'auto',
};
const itemStyle: React.CSSProperties = {
  display: 'flex',
  alignItems: 'center',
  padding: '6px 8px',
  borderLeft: '3px solid',
  marginBottom: 4,
  background: 'rgba(255,255,255,0.04)',
};
const kindStyle: React.CSSProperties = {
  width: 36,
  fontSize: 11,
  color: '#bbb',
  marginRight: 8,
  flexShrink: 0,
};
const textStyle: React.CSSProperties = {
  flex: 1,
  fontSize: 12,
  color: '#eee',
  lineHeight: 1.4,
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
