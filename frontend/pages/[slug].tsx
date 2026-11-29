import { GetStaticPropsResult, GetStaticPathsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import Template from "templates/Content";
import { PageSummary } from "api/@types";
import { client, isNotFound } from "lib/client";
import { REVALIDATE_INTERVAL_SECONDS } from "lib/env";
import { renderMarkdown } from "lib/markdown";
import { withLayoutProps } from "lib/site";
import title from "lib/title";

type Context = {
  params: { slug: string };
};

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  source: MDXRemoteSerializeResult;
  matter: PageSummary;
};

export const getStaticProps = withLayoutProps(
  async ({
    params: { slug },
  }: Context): Promise<GetStaticPropsResult<ErrorProps | Props>> => {
    try {
      const { body, ...matter } = await client.pages.$get({ query: { slug } });
      return {
        props: { source: await renderMarkdown(body), matter },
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

/** 固定ページは、はじめて開かれたとき（または保存したとき）に作る */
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
