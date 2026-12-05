import { HttpError } from "http-errors-enhanced";
import useSWR from "swr";
import type { BadgeStatusResponse } from "pages/api/badge-status";

const key = "/api/badge-status" as const;

async function fetcher(url: typeof key): Promise<BadgeStatusResponse> {
  const res = await fetch(url);
  if (!res.ok) throw new HttpError(res.status, res.statusText);
  return res.json();
}

/**
 * ダッシュボードの「受講中のコース」と「取得したバッジ」
 *
 * タブを切り替えても取り直さない（同じ結果を使う）。画面を開き直したら取り直す。
 */
export default function useBadgeStatus() {
  return useSWR<BadgeStatusResponse, HttpError>(key, fetcher, {
    revalidateOnFocus: false,
    revalidateOnReconnect: false,
    shouldRetryOnError: false,
  });
}
