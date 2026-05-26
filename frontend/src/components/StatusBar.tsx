import React from 'react';
import type { StatusPayload } from '../types';

/**
 * Header bar showing what build the assistant is aligned with and how fresh
 * the meta data is. Critical for the user's trust — when data is stale they
 * need to know *before* acting on advice.
 */
export function StatusBar({ status, online }: { status: StatusPayload | null; online: boolean }) {
  if (!status || !online) {
    return (
      <div style={{ ...barStyle, background: 'rgba(180,40,40,0.7)' }}>
        后台未连接 — 请确认 hsbg backend 正在 127.0.0.1:8765 运行
      </div>
    );
  }
  const freshness = formatFreshness(status.last_synced_at);
  const stale = isStale(status.last_synced_at);
  return (
    <div
      style={{
        ...barStyle,
        background: stale ? 'rgba(150,80,20,0.8)' : 'rgba(20,80,40,0.8)',
      }}
    >
      <span>Build {status.build ?? '—'}</span>
      <span>·</span>
      <span>Meta {status.meta_week ?? '—'}</span>
      <span>·</span>
      <span>{freshness}</span>
    </div>
  );
}

function formatFreshness(iso: string | null): string {
  if (!iso) return '未同步';
  const synced = new Date(iso).getTime();
  const ageMin = Math.round((Date.now() - synced) / 60_000);
  if (ageMin < 1) return '刚刚同步';
  if (ageMin < 60) return `${ageMin} 分钟前同步`;
  const hours = Math.round(ageMin / 60);
  if (hours < 24) return `${hours} 小时前同步`;
  return `${Math.round(hours / 24)} 天前同步`;
}

function isStale(iso: string | null): boolean {
  if (!iso) return true;
  const ageDays = (Date.now() - new Date(iso).getTime()) / 86_400_000;
  return ageDays > 14;
}

const barStyle: React.CSSProperties = {
  display: 'flex',
  gap: 6,
  alignItems: 'center',
  fontSize: 11,
  color: '#fff',
  padding: '6px 10px',
  borderRadius: 6,
  marginBottom: 8,
};
