import { GetStaticPropsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import Template from "templates/Posts";
import { PostSummary } from "api/@types";
import { client } from "lib/client";
import { REVALIDATE_INTERVAL_SECONDS } from "lib/env";
import { staticError, withStaticLayoutProps } from "lib/site";
import title from "lib/title";

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  posts: PostSummary[];
};

export const getStaticProps = withStaticLayoutProps(
  async (): Promise<GetStaticPropsResult<ErrorProps | Props>> => {
    try {
      const posts = await client.posts.list.$get();
      return { props: { posts }, revalidate: REVALIDATE_INTERVAL_SECONDS };
    } catch (e) {
      return staticError(e);
    }
  },
);

export default function Page(props: ErrorProps | Props) {
  if ("statusCode" in props) return <Error {...props} />;
  return (
    <>
      <Head>
        <title>{title("お知らせ")}</title>
        <meta property="og:title" content={title("お知らせ")} />
      </Head>
      <Template {...props} />
    </>
  );
}
