import { GetServerSidePropsResult } from "next";
import type { ServerResponse } from "node:http";
import Error from "next/error";
import Head from "next/head";
import { client, getErrorProps } from "lib/client";
import title from "lib/title";
import { BadgeDetail1, BadgeDetail2 } from "api/@types";
import Template from "templates/WisdomBadges";
import { getSite, withLayoutProps } from "lib/site";

export type Context = {
  params: { wisdomBadgesId: string };
  res: ServerResponse;
};

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type Props = {
  wisdomBadges: BadgeDetail1;
  knowledgeBadgesList: BadgeDetail2[];
  /** 教員育成指標を出すか（出さないなら「認定している教育委員会を見る」も出さない。管理画面の 6-3 で設定） */
  showFrameworks: boolean;
};

export const getServerSideProps = withLayoutProps(async function ({
  params: { wisdomBadgesId },
  res,
}: Context): Promise<GetServerSidePropsResult<ErrorProps | Props>> {
  try {
    const [wisdomBadges] = await client.badges.$get({
      query: {
        badges_ids: wisdomBadgesId,
        badges_type: "wisdom" as const,
        published_only: true,
      },
    });
    if (!("portal_category_id" in wisdomBadges))
      return {
        props: {
          title: "wisdomBadges missing portalCategory",
          statusCode: 404,
        },
      };
    if (!("knowledge_badges_list" in wisdomBadges.detail))
      return { props: { title: "KnowledgeBadges Not Found", statusCode: 404 } };
    // スタンプのないバッジでは、スタンプを問い合わせない（空の ID で問い合わせると 400 になる）
    const knowledgeBadgesIds = wisdomBadges.detail.knowledge_badges_list;
    const knowledgeBadgesList =
      knowledgeBadgesIds.length === 0
        ? []
        : await client.badges.$get({
            query: {
              badges_ids: knowledgeBadgesIds.join(","),
              badges_type: "knowledge",
              published_only: true,
            },
          });
    // 設定を読めないときは、今までどおり「認定している教育委員会を見る」を出す（設定を読めないだけでページをエラーにしない）
    const site = await getSite().catch(() => null);
    return {
      props: {
        wisdomBadges,
        knowledgeBadgesList,
        showFrameworks: site?.show_frameworks ?? true,
      },
    };
  } catch (e) {
    const errorProps = await getErrorProps(e);
    // ポータル非表示のバッジは、URL を直接開いても中身を出さない（API が 404 を返す）
    if (errorProps.statusCode === 404) {
      res.statusCode = 404;
      return { props: { ...errorProps, title: "バッジが見つかりません" } };
    }
    return { props: errorProps };
  }
});

export default function Page(props: ErrorProps | Props) {
  if ("statusCode" in props) return <Error {...props} />;
  return (
    <>
      <Head>
        <title>{title(props.wisdomBadges.name)}</title>
        <meta property="og:title" content={title(props.wisdomBadges.name)} />
      </Head>
      <Template {...props} />
    </>
  );
}
