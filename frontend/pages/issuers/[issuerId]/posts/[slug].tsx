import { GetStaticPropsResult, GetStaticPathsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import Template from "templates/Post";
import { Issuer, PostSummary } from "api/@types";
import { client, isNotFound } from "lib/client";
import { NEXT_PUBLIC_API_MOCKING, REVALIDATE_INTERVAL_SECONDS } from "lib/env";
import { renderMarkdown } from "lib/markdown";
import { withLayoutProps } from "lib/site";
import title from "lib/title";

type Context = {
  params: { issuerId: string; slug: string };
};

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  issuer: Issuer;
  source: MDXRemoteSerializeResult;
  matter: PostSummary;
};

async function findIssuer(issuerId: number): Promise<Issuer | undefined> {
  const issuers = await client.issuer.list.$get();
  if (NEXT_PUBLIC_API_MOCKING && issuers[0])
    return { ...issuers[0], issuer_id: issuerId } satisfies Issuer;
  return issuers.find((issuer) => issuer.issuer_id === issuerId);
}

export const getStaticProps = withLayoutProps(
  async ({
    params: { issuerId, slug },
  }: Context): Promise<GetStaticPropsResult<ErrorProps | Props>> => {
    try {
      const [issuer, { body, ...matter }] = await Promise.all([
        findIssuer(Number(issuerId)),
        client.posts.$get({ query: { slug, issuer_id: Number(issuerId) } }),
      ]);
      if (!issuer)
        return { notFound: true, revalidate: REVALIDATE_INTERVAL_SECONDS };
      return {
        props: { issuer, source: await renderMarkdown(body), matter },
        revalidate: REVALIDATE_INTERVAL_SECONDS,
      };
    } catch (e) {
      if (isNotFound(e))
        return { notFound: true, revalidate: REVALIDATE_INTERVAL_SECONDS };
      return {
        props: { title: "Internal Server Error", statusCode: 500 },
        revalidate: REVALIDATE_INTERVAL_SECONDS,
      };
    }
  },
);

/** 機関のお知らせのページは、はじめて開かれたとき（または保存したとき）に作る */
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
        <title>{title(props.matter.title)}</title>
        <meta property="og:title" content={title(props.matter.title)} />
      </Head>
      <Template {...props} />
    </>
  );
}
