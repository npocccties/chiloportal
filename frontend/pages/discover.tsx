import { GetServerSidePropsResult } from "next";
import Error from "next/error";
import Head from "next/head";
import { client, getErrorProps } from "lib/client";
import Template from "templates/Discover";
import Nav from "components/DiscoverNav";
import MobileNav from "components/DiscoverDialog";
import title from "lib/title";
import {
  BadgeDetail1,
  BadgeDetail2,
  Issuer,
  PortalCategory,
  Consumer,
  Framework,
  Stage,
  FieldDetail,
  Field3d,
  DiscoverLink,
} from "api/@types";
import parsePageQuery from "lib/parse-page-query";
import { Sort, parseSortQuery } from "lib/sort";
import { NEXT_PUBLIC_API_MOCKING } from "lib/env";
import { getSite, withLayoutProps } from "lib/site";

type AllBadgesQuery = {
  by?: "all";
  p?: string;
  sort?: Sort;
};
type IssuerBadgesQuery = {
  by: "issuer";
  issuer_id: string;
  p?: string;
  sort?: Sort;
};
type CategoryBadgesQuery = {
  by: "category";
  portal_category_id: string;
  p?: string;
  sort?: Sort;
};
type FrameworkBadgesQuery = {
  by: "framework";
  consumer_id: string;
  framework_id: string;
  stage_id?: string;
};
export type Query =
  | AllBadgesQuery
  | IssuerBadgesQuery
  | CategoryBadgesQuery
  | FrameworkBadgesQuery;
export type Context = {
  query: Query;
};

type ErrorProps = {
  title: string;
  statusCode: number;
};

export type AllBadges = {
  type: "all";
  badges: Awaited<ReturnType<typeof client.badges.list.$get>>;
};
export type IssuerBadges = {
  type: "issuer";
  issuer: Issuer;
  badges: Awaited<ReturnType<typeof client.badges.list.$get>>;
};
export type CategoryBadges = {
  type: "category";
  portalCategory: PortalCategory;
  badges: Awaited<ReturnType<typeof client.badges.list.$get>>;
};
export type FrameworkBadges = {
  type: "framework";
  consumer: Consumer;
  framework: Framework;
  stages: Stage[];
  /** ステージがまだないフレームワークでは undefined（#4） */
  stage?: Stage;
  field: FieldDetail;
  badges: Record<Field3d["field_id"], (BadgeDetail1 | BadgeDetail2)[]>;
};
export type Nav = {
  issuers: Issuer[];
  portalCategories: PortalCategory[];
  consumers: Consumer[];
  frameworks: Record<Consumer["consumer_id"], Framework[]>;
  /** サイドメニューの先頭・最後に出すリンク（管理画面の 5-2 で設定） */
  discoverLinks: DiscoverLink[];
  /** 教員育成指標を出すか（管理画面の 6-3 で設定） */
  showFrameworks: boolean;
};
export type Props = (
  | AllBadges
  | IssuerBadges
  | CategoryBadges
  | FrameworkBadges
) &
  Nav;

export const getServerSideProps = withLayoutProps(async function ({
  query,
}: Context): Promise<GetServerSidePropsResult<ErrorProps | Props>> {
  try {
    // サイドメニューの設定は、ほかの一覧と並べて取る。
    // 得られなければ、リンクなし・教員育成指標を出す（今までどおりの表示）にする。設定を読めないだけでページを
    // エラーにしないため。「出さない」設定のときに API が一時的に失敗すると、その間だけ教員育成指標が出る
    const [issuers, portalCategories, site] = await Promise.all([
      client.issuer.list.$get(),
      client.portalCategory.list.$get({
        query: { published_only: true },
      }),
      getSite().catch(() => null),
    ]);
    const discoverLinks = site?.discover_links ?? [];
    const showFrameworks = site?.show_frameworks ?? true;
    // 教員育成指標を出さない設定なら、教育委員会と教員育成指標を取らず、教員育成指標の一覧も開かない
    const consumers = showFrameworks ? await client.consumer.list.$get() : [];
    const frameworks = await Promise.all(
      consumers.map(({ consumer_id }) =>
        client.consumer.framework.list
          .$get({ query: { consumer_id: Number(consumer_id) } })
          .then((result) => [consumer_id, result] as const),
      ),
    ).then((result) => Object.fromEntries(result));
    if (query.by === "issuer") {
      const pageNumber = parsePageQuery(query.p);
      const issuer = NEXT_PUBLIC_API_MOCKING
        ? issuers[0]
        : issuers.find(
            ({ issuer_id }) => issuer_id === Number(query.issuer_id),
          );
      if (!issuer)
        return { props: { title: "Issuer Not Found", statusCode: 404 } };
      const badges = await client.badges.list.$get({
        query: {
          issuer_id: Number(query.issuer_id),
          page_number: pageNumber,
          published_only: true,
          sort: parseSortQuery("sort" in query ? query.sort : undefined),
        },
      });
      return {
        props: {
          type: "issuer",
          badges,
          issuers,
          portalCategories,
          consumers,
          frameworks,
          discoverLinks,
          showFrameworks,
          issuer,
        },
      };
    }
    if (query.by === "category") {
      const pageNumber = parsePageQuery(query.p);
      const portalCategory = NEXT_PUBLIC_API_MOCKING
        ? portalCategories[0]
        : portalCategories.find(
            ({ portal_category_id }) =>
              portal_category_id === Number(query.portal_category_id),
          );
      if (!portalCategory)
        return { props: { title: "Category Not Found", statusCode: 404 } };
      const badges = await client.badges.list.$get({
        query: {
          portal_category_id: Number(query.portal_category_id),
          page_number: pageNumber,
          published_only: true,
          sort: parseSortQuery("sort" in query ? query.sort : undefined),
        },
      });
      return {
        props: {
          type: "category",
          badges,
          issuers,
          portalCategories,
          consumers,
          frameworks,
          discoverLinks,
          showFrameworks,
          portalCategory,
        },
      };
    }
    if (query.by === "framework") {
      if (!showFrameworks)
        return { props: { title: "Not Found", statusCode: 404 } };
      const consumer = await client.consumer.$get({
        query: { consumer_id: Number(query.consumer_id) },
      });
      const framework = await client.framework.$get({
        query: { framework_id: Number(query.framework_id) },
      });
      const stages = await client.framework.stage.list.$get({
        query: { framework_id: Number(query.framework_id) },
      });
      const stage =
        !NEXT_PUBLIC_API_MOCKING && query.stage_id
          ? stages.find((stage) => stage.stage_id === Number(query.stage_id))
          : stages[0];
      // 指定したステージがないときは 404。ステージがまだないフレームワークは、stage_id の指定があっても空で表示する（#4）
      if (!stage && stages.length > 0)
        return { props: { title: "Stage Not Found", statusCode: 404 } };
      const field = stage
        ? await client.stage.field.list.$get({
            query: { stage_id: Number(stage.stage_id), published_only: true },
          })
        : { field1: [] };
      const badges = await Promise.all(
        field.field1.flatMap(({ field2 }) =>
          field2.flatMap(({ field3 }) =>
            field3.flatMap(({ field_id, wisdom_badges }) =>
              client.badges
                .$get({
                  query: {
                    badges_type: "wisdom",
                    badges_ids: wisdom_badges.join(","),
                    published_only: true,
                  },
                })
                .then((result) => [field_id, result] as const),
            ),
          ),
        ),
      ).then((result) => Object.fromEntries(result));
      return {
        props: {
          type: "framework",
          badges,
          issuers,
          portalCategories,
          consumers,
          frameworks,
          discoverLinks,
          showFrameworks,
          consumer,
          framework,
          stages,
          ...(stage && { stage }),
          field,
        },
      };
    }
    const pageNumber = parsePageQuery(query.p);
    const badges = await client.badges.list.$get({
      query: {
        page_number: pageNumber,
        published_only: true,
        sort: parseSortQuery("sort" in query ? query.sort : undefined),
      },
    });
    return {
      props: {
        type: "all",
        badges,
        issuers,
        portalCategories,
        consumers,
        frameworks,
        discoverLinks,
        showFrameworks,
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
        <title>{title("研修コースを探す")}</title>
        <meta property="og:title" content={title("研修コースを探す")} />
      </Head>
      <Template {...props}>
        <Nav {...props} className="hidden md:block" />
        <MobileNav {...props} className="md:hidden mb-4" />
      </Template>
    </>
  );
}
