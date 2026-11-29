import { GetStaticPropsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import { MDXRemoteSerializeResult } from "next-mdx-remote";
import Template from "templates/Top";
import title from "lib/title";
import { renderMarkdown } from "lib/markdown";
import { getSite, withLayoutProps } from "lib/site";
import { REVALIDATE_INTERVAL_SECONDS } from "lib/env";
import { Site } from "api/@types";

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  buttons: Site["top"]["buttons"];
  source: MDXRemoteSerializeResult | null;
  banners: Site["top"]["banners"];
};

export const getStaticProps = withLayoutProps(
  async (): Promise<GetStaticPropsResult<ErrorProps | Props>> => {
    try {
      const { top } = await getSite();
      return {
        props: {
          buttons: top.buttons,
          source: top.body.trim() ? await renderMarkdown(top.body) : null,
          banners: top.banners,
        },
        revalidate: REVALIDATE_INTERVAL_SECONDS,
      };
    } catch {
      return {
        props: { title: "Internal Server Error", statusCode: 500 },
        revalidate: REVALIDATE_INTERVAL_SECONDS,
      };
    }
  },
);

export default function Page(props: ErrorProps | Props) {
  if ("statusCode" in props) return <Error {...props} />;
  return (
    <>
      <Head>
        <title>{title("自ら学びつづけるすべての人々へ")}</title>
        <meta
          property="og:title"
          content={title("自ら学びつづけるすべての人々へ")}
        />
      </Head>
      <Template {...props} />
    </>
  );
}
