import { NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL } from "lib/env";
import { chilowalletClient, client, getErrorProps } from "lib/client";
import { JWT_DEBUG_VALUE } from "lib/env";
import title from "lib/title";
import { GetServerSidePropsContext, GetServerSidePropsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import Template from "templates/Dashboard";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import { PostSummary } from "api/@types";
import { renderMarkdown } from "lib/markdown";
import { getSite, withLayoutProps } from "lib/site";

export type Query = { tab?: "course" | "badge" };

export type Context = GetServerSidePropsContext & {
  query: Query;
};

export type BadgeStatus = Exclude<
  Awaited<
    ReturnType<typeof chilowalletClient.badge.status.list.$get>
  >["lms_badge_list"],
  undefined
>[number];

export type BadgeStatusList = BadgeStatus[];

export type ErrorCode = Awaited<
  ReturnType<typeof chilowalletClient.badge.status.list.$get>
>["error_code"];

type ErrorProps = {
  title: string;
  statusCode: number;
};

/**
 * 受講中のコースと取得したバッジは、画面を出したあとに /api/badge-status から取る（#63・#17）。
 * ウォレットの応答を待たずに、画面の枠と右側の案内を先に出すため。
 */
export type Props = {
  tab: "course" | "badge";
  posts: PostSummary[];
  /** 右側の案内（見出しと本文） */
  sections: { heading: string; source: MDXRemoteSerializeResult }[];
};

/** 右側のお知らせと案内。得られなければ空にする */
async function getSide(): Promise<Pick<Props, "posts" | "sections">> {
  const [posts, site] = await Promise.all([
    client.posts.list.$get().catch(() => []),
    getSite().catch(() => null),
  ]);
  const sections = await Promise.all(
    (site?.dashboard ?? []).map(async ({ heading, body }) => ({
      heading,
      source: await renderMarkdown(body),
    })),
  );
  return { posts, sections };
}

export const getServerSideProps = withLayoutProps(async function ({
  req,
  query: { tab = "course" },
}: Context): Promise<GetServerSidePropsResult<ErrorProps | Props>> {
  try {
    const cookie = req.cookies.session_cookie ?? JWT_DEBUG_VALUE;
    if (!cookie)
      return {
        redirect: {
          destination: NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL,
          permanent: false,
        },
      };
    const side = await getSide();
    return { props: { tab, ...side } };
  } catch (e) {
    return { props: await getErrorProps(e) };
  }
});

export default function Page(props: ErrorProps | Props) {
  if ("statusCode" in props) return <Error {...props} />;
  return (
    <>
      <Head>
        <title>{title("あなたのダッシュボード")}</title>
        <meta property="og:title" content={title("あなたのダッシュボード")} />
      </Head>
      <Template {...props} />
    </>
  );
}
