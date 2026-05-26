import React from 'react';
import type { BattlePrediction } from '../types';

/** Tri-color stacked bar: win (green) / tie (gray) / loss (red). */
export function WinRateBar({ stats }: { stats: BattlePrediction | null }) {
  if (!stats) {
    return (
      <div style={containerStyle}>
        <div style={placeholderStyle}>等待战斗预测…</div>
      </div>
    );
  }
  const winPct = Math.round(stats.win * 100);
  const tiePct = Math.round(stats.tie * 100);
  const lossPct = Math.max(0, 100 - winPct - tiePct);

  return (
    <div style={containerStyle}>
      <div style={labelRowStyle}>
        <span style={{ color: '#5bd17f' }}>胜 {winPct}%</span>
        <span style={{ color: '#bdbdbd' }}>平 {tiePct}%</span>
        <span style={{ color: '#ff6b6b' }}>负 {lossPct}%</span>
      </div>
      <div style={barRowStyle}>
        <div style={{ ...segStyle, width: `${winPct}%`, background: '#5bd17f' }} />
        <div style={{ ...segStyle, width: `${tiePct}%`, background: '#888' }} />
        <div style={{ ...segStyle, width: `${lossPct}%`, background: '#ff6b6b' }} />
      </div>
      <div style={metaRowStyle}>
        期望伤害 +{stats.avg_damage_dealt.toFixed(1)} / -{stats.avg_damage_taken.toFixed(1)}
        {stats.lethal_rate > 0.01 && (
          <span style={{ marginLeft: 8, color: '#ffb74d' }}>
            致死概率 {Math.round(stats.lethal_rate * 100)}%
          </span>
        )}
      </div>
    </div>
  );
}

const containerStyle: React.CSSProperties = {
  background: 'rgba(0,0,0,0.55)',
  borderRadius: 10,
  padding: 12,
  marginBottom: 8,
};
const labelRowStyle: React.CSSProperties = {
  display: 'flex',
  justifyContent: 'space-between',
  fontSize: 13,
  marginBottom: 6,
};
const barRowStyle: React.CSSProperties = {
  display: 'flex',
  height: 10,
  borderRadius: 5,
  overflow: 'hidden',
};
const segStyle: React.CSSProperties = {
  height: '100%',
  transition: 'width 0.3s ease',
};
const metaRowStyle: React.CSSProperties = {
  fontSize: 11,
  color: '#ccc',
  marginTop: 6,
};
const placeholderStyle: React.CSSProperties = {
  textAlign: 'center',
  padding: '14px 0',
  fontSize: 12,
  color: '#bbb',
};
