import { LinkProps } from "next/link";
import { createContext, useContext } from "react";
import useSWRImmutable from "swr/immutable";
import { MenuItem, Site } from "api/@types";
import { client } from "lib/client";

/** すべてのページに共通の情報（メニュー・フッター） */
export type LayoutProps = { menu: MenuItem[] };

/** ページのデータ（props.layout）から、メニュー・フッターに渡す */
export const LayoutContext = createContext<LayoutProps | undefined>(undefined);

/** メニュー・フッター、トップページの欄、ダッシュボードの案内を得る関数 */
export async function getSite(): Promise<Site> {
  return client.site.$get();
}

/** メニュー・フッターの情報を得る関数（要：サーバーサイドでの実行） */
export async function getLayoutProps(): Promise<LayoutProps> {
  const { menu } = await getSite();
  return { menu };
}

type PropsResult = { props: object | Promise<object> } | object;

/** 次のビルドの段階か否か（ビルドのときは、API が止まっていてもビルドを止めない） */
const isBuildPhase = (): boolean =>
  process.env.NEXT_PHASE === "phase-production-build";

/** ビルドのときに API から得られなかったページを、作り直すまでの間隔（秒） */
const BUILD_ERROR_REVALIDATE_SECONDS = 10;

/**
 * 前もって作るページ（getStaticProps）で API から得られなかったときの扱い
 *
 * 動いているときは例外を投げ、前に作った正常なページを残す（エラーのページを作って配らない）。
 * ビルドのときだけは、エラーのページを作り、短い間隔で作り直す。
 */
export function staticError(e: unknown): {
  props: { title: string; statusCode: number };
  revalidate: number;
} {
  if (!isBuildPhase()) throw e;
  return {
    props: { title: "Internal Server Error", statusCode: 500 },
    revalidate: BUILD_ERROR_REVALIDATE_SECONDS,
  };
}

function wrap<Args extends unknown[], Result extends PropsResult>(
  getProps: (...args: Args) => Promise<Result>,
  getLayout: () => Promise<LayoutProps>,
): (...args: Args) => Promise<Result> {
  return async (...args) => {
    const [result, layout] = await Promise.all([
      getProps(...args),
      getLayout(),
    ]);
    if (!("props" in result)) return result;
    const props = await result.props;
    return { ...result, props: { ...props, layout } };
  };
}

/**
 * 開くたびに作るページ（getServerSideProps）に、メニュー・フッターの情報（props.layout）を足す
 *
 * メニュー・フッターが得られなくても、ページは出す（メニュー・フッターは空）。
 * すべてのページのデータを得る関数は、これか withStaticLayoutProps で包む（lib/site.test.ts で確かめる）。
 */
export function withLayoutProps<
  Args extends unknown[],
  Result extends PropsResult,
>(
  getProps: (...args: Args) => Promise<Result>,
): (...args: Args) => Promise<Result> {
  return wrap(getProps, () => getLayoutProps().catch(() => ({ menu: [] })));
}

/**
 * 前もって作るページ（getStaticProps）に、メニュー・フッターの情報（props.layout）を足す
 *
 * メニュー・フッターが得られないときは、メニュー・フッターが空のページを作って配らないよう、作り直しをやめる
 * （前に作ったページを残す。ビルドのときだけは空にして、短い間隔で作り直す）。
 */
export function withStaticLayoutProps<
  Args extends unknown[],
  Result extends PropsResult,
>(
  getProps: (...args: Args) => Promise<Result>,
): (...args: Args) => Promise<Result> {
  return async (...args) => {
    let failed = false;
    const result = await wrap(getProps, () =>
      getLayoutProps().catch((e: unknown) => {
        if (!isBuildPhase()) throw e;
        failed = true;
        return { menu: [] };
      }),
    )(...args);
    if (!failed || !("props" in result)) return result;
    return { ...result, revalidate: BUILD_ERROR_REVALIDATE_SECONDS };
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
  // 固定ページの URL は /slug（lib/$path は生成するファイルで、テストのときにないことがあるので使わない）
  return `/${encodeURIComponent(item.slug ?? "")}`;
}

/** ポータルの外へのリンクか否か（新しいタブで開く）。/ から始まるパスはポータルの中 */
export const isExternalUrl = (url: string): boolean => /^https?:\/\//.test(url);

/** メニュー・フッターの項目が、ポータルの外へのリンクか否か */
export const isExternal = (item: MenuItem): boolean =>
  Boolean(item.url && isExternalUrl(item.url));
