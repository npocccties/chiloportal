import { GetStaticPropsResult, GetStaticPathsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import { client } from "lib/client";
import Template from "templates/Issuer";
import { NEXT_PUBLIC_API_MOCKING, REVALIDATE_INTERVAL_SECONDS } from "lib/env";
import { withLayoutProps } from "lib/site";
import title from "lib/title";
import { PortalCategory, Issuer, PostSummary } from "api/@types";

export type Context = {
  params: { issuerId: string };
};

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  portalCategories: PortalCategory[];
  issuerBadgesCount: number;
  portalCategoryBadgesCounts: number[];
  issuer: Issuer;
  posts: PostSummary[];
};

async function findIssuer(issuerId: number): Promise<Issuer | undefined> {
  const issuers = await client.issuer.list.$get();
  if (NEXT_PUBLIC_API_MOCKING && issuers[0])
    return { ...issuers[0], issuer_id: issuerId } satisfies Issuer;
  return issuers.find((issuer) => issuer.issuer_id === issuerId);
}

export const getStaticProps = withLayoutProps(
  async ({
    params: { issuerId },
  }: Context): Promise<GetStaticPropsResult<ErrorProps | Props>> => {
    let issuer: Issuer | undefined;
    let posts: PostSummary[];
    try {
      [issuer, posts] = await Promise.all([
        findIssuer(Number(issuerId)),
        client.posts.list.$get({ query: { issuer_id: Number(issuerId) } }),
      ]);
    } catch {
      return {
        revalidate: REVALIDATE_INTERVAL_SECONDS,
        props: { title: "Internal Server Error", statusCode: 500 },
      };
    }
    if (!issuer)
      return { notFound: true, revalidate: REVALIDATE_INTERVAL_SECONDS };
    const portalCategories = await client.portalCategory.list
      .$get({ query: { published_only: true } })
      .catch(() => []);
    const issuerBadgesCount = await client.badges.list
      .$get({
        query: {
          issuer_id: Number(issuerId),
          published_only: true,
        },
      })
      .then(({ total_count }) => total_count)
      .catch(() => 0);
    const portalCategoryBadgesCounts = await Promise.all(
      portalCategories.map((portalCategory) =>
        client.badges.list
          .$get({
            query: {
              issuer_id: Number(issuerId),
              portal_category_id: portalCategory.portal_category_id,
              published_only: true,
            },
          })
          .then(({ total_count }) => total_count)
          .catch(() => 0),
      ),
    );
    return {
      revalidate: REVALIDATE_INTERVAL_SECONDS,
      props: {
        issuerBadgesCount,
        portalCategoryBadgesCounts,
        portalCategories,
        issuer,
        posts,
      },
    };
  },
);

/** 機関ページは、はじめて開かれたとき（または保存したとき）に作る。管理画面で登録した機関にもページができる */
export async function getStaticPaths(): Promise<
  GetStaticPathsResult<Context["params"]>
> {
  return { paths: [], fallback: "blocking" };
}

export default function Page(props: ErrorProps | Props) {
  if ("statusCode" in props) return <Error {...props} />;
  return (
    <>
      <Head>
        <title>{title(props.issuer.name)}</title>
        <meta property="og:title" content={title(props.issuer.name)} />
      </Head>
      <Template {...props} />
    </>
  );
}
