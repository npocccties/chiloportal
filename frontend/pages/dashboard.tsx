import {
  groupByEarnable,
  isCurrentCourse,
  isEarnedBadge,
  sortByDescendingAccessDateTime,
  sortByDescendingImportDateTime,
} from "lib/badge-status-list";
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

export type Props = {
  tab: "course" | "badge";
  currentCourses: BadgeStatusList;
  earnedBadges: BadgeStatusList;
  errorCode?: ErrorCode;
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
    const [response, side] = await Promise.all([
      chilowalletClient.badge.status.list.$get({
        config: {
          headers: {
            Cookie: `session_cookie=${cookie}`,
          },
        },
      }),
      getSide(),
    ]);
    const badgeStatusList: BadgeStatusList =
      // @ts-expect-error https://github.com/npocccties/chilowallet/issues/92
      response.user_badgestatuslist.lms_badge_list ?? [];
    // @ts-expect-error https://github.com/npocccties/chilowallet/issues/92
    const errorCode: ErrorCode = response.user_badgestatuslist.error_code;
    const currentCourses = groupByEarnable(
      badgeStatusList
        .filter(isCurrentCourse)
        .toSorted(sortByDescendingAccessDateTime),
    );
    const earnedBadges = badgeStatusList
      .filter(isEarnedBadge)
      .toSorted(sortByDescendingImportDateTime);
    return {
      props: {
        tab,
        currentCourses: [
          ...(currentCourses.earnable ?? []),
          ...(currentCourses.unearnable ?? []),
        ],
        earnedBadges,
        errorCode,
        ...side,
      },
    };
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
