import { LinkProps } from "next/link";
import { createContext, useContext } from "react";
import useSWRImmutable from "swr/immutable";
import { MenuItem, Site } from "api/@types";
import { client } from "lib/client";
import { pagesPath } from "lib/$path";

/** すべてのページに共通の情報（メニュー・フッター） */
export type LayoutProps = { menu: MenuItem[] };

/** ページのデータ（props.layout）から、メニュー・フッターに渡す */
export const LayoutContext = createContext<LayoutProps | undefined>(undefined);

/** メニュー・フッター、トップページの欄、ダッシュボードの案内を得る関数 */
export async function getSite(): Promise<Site> {
  return client.site.$get();
}

/** メニュー・フッターの情報を得る関数（要：サーバーサイドでの実行）。得られなければ空にする */
export async function getLayoutProps(): Promise<LayoutProps> {
  try {
    const { menu } = await getSite();
    return { menu };
  } catch {
    return { menu: [] };
  }
}

type PropsResult = { props: object | Promise<object> } | object;

/**
 * ページのデータを得る関数（getStaticProps / getServerSideProps）に、メニュー・フッターの情報（props.layout）を足す
 *
 * すべてのページのデータを得る関数は、これで包む（lib/site.test.ts で確かめる）。
 */
export function withLayoutProps<
  Args extends unknown[],
  Result extends PropsResult,
>(
  getProps: (...args: Args) => Promise<Result>,
): (...args: Args) => Promise<Result> {
  return async (...args) => {
    const [result, layout] = await Promise.all([
      getProps(...args),
      getLayoutProps(),
    ]);
    if (!("props" in result)) return result;
    const props = await result.props;
    return { ...result, props: { ...props, layout } };
  };
}

/**
 * メニュー・フッターの項目
 *
 * ページのデータにない場合（404 のページなど）は、ブラウザで問い合わせる。
 */
export function useMenu(): MenuItem[] {
  const layout = useContext(LayoutContext);
  const { data } = useSWRImmutable(layout ? null : "site", getSite);
  return layout?.menu ?? data?.menu ?? [];
}

/** メニュー・フッターの項目のリンク先（固定ページか外部リンク） */
export function menuHref(item: MenuItem): LinkProps["href"] {
  if (item.url) return item.url;
  return pagesPath._slug(item.slug ?? "").$url();
}

/** ポータルの外へのリンクか否か（新しいタブで開く）。/ から始まるパスはポータルの中 */
export const isExternalUrl = (url: string): boolean => /^https?:\/\//.test(url);

/** メニュー・フッターの項目が、ポータルの外へのリンクか否か */
export const isExternal = (item: MenuItem): boolean =>
  Boolean(item.url && isExternalUrl(item.url));
