# frontend

## 動作環境

- OS: Unix 系（Windows では [WSL](https://docs.microsoft.com/ja-jp/windows/wsl/install) 等をお使いください）
- Node.js: [Active LTS](https://nodejs.org/en/about/releases/)
- Docker (任意)

## 開発

動作環境を用意したのち、ベアメタル環境あるいは Docker 環境にて以下のコマンドを実行すると開発サーバーが起動します。

開発サーバーが起動したのち、ブラウザーで[http://localhost:3000](http://localhost:3000) にアクセスすることで、開発中のアプリケーションを確認することができます。

### ベアメタル環境

モックサーバーを有効化し、フロントエンドの開発サーバーを起動する場合は、以下の手順を実施してください。

```shell
npm i -g corepack # パッケージマネージャーをバージョン管理するツールのインストール https://yarnpkg.com/corepack
yarn install # NPM パッケージのインストール
yarn dev # 開発サーバーの起動
```

モックサーバーを無効化し、バックエンドの開発サーバーを使用しつつ静的サイト生成の動作確認をする場合は、以下の手順を実施してください。

```shell
yarn install # NPM パッケージのインストール
cat << EOL > .env.test # テスト用環境変数の用意
> NEXT_PUBLIC_API_MOCKING=false # モックサーバーを無効化
> NEXT_PUBLIC_API_BASE_URL=<API のベースとなる URL>
> NEXT_PUBLIC_BASE_URL=<ベースとなる URL>
> NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL=<Shibboleth SP ログイン URL>
> EOL
NODE_ENV=test yarn build # テスト環境変数でのアプリケーションのビルド
yarn start # テストサーバーの起動
```

### Docker 環境

```shell
cp .env.development .env # 環境変数の用意 (別途 .env.test 作成でも可)
docker build -t frontend -f ../Dockerfile.frontend .. # Docker イメージのビルド
docker run --rm -p 3000:3000 frontend # Docker コンテナの起動
```

## 環境変数

| 変数名                               | 説明                                                                                                                             | デフォルト値                               |
| :----------------------------------- | :------------------------------------------------------------------------------------------------------------------------------- | :----------------------------------------- |
| JWT_DEBUG_VALUE                      | デバッグ用 JWT                                                                                                                   | なし                                       |
| JWT_VERIFICATION_KEY_BASE64          | JWT 署名検証鍵（PEM 形式）の Base64 エンコード                                                                                   | なし                                       |
| NEXT_PUBLIC_API_BASE_URL             | API のベースとなる URL                                                                                                           | なし                                       |
| NEXT_PUBLIC_API_MOCKING              | API モックの使用をするか否か（真偽値[^yn]）                                                                                      | 偽                                         |
| NEXT_PUBLIC_API_PER_PAGE             | API におけるページネーションのページあたり件数                                                                                   | `30`                                       |
| NEXT_PUBLIC_BADGE_ANALYSIS_URL       | バッジ分析の URL                                                                                                                 | "https://badge-analysis.example.org/"      |
| NEXT_PUBLIC_BASE_URL                 | ベースとなる URL                                                                                                                 | "https://portal.example.org/"              |
| NEXT_PUBLIC_CHILOWALLET_API_BASE_URL | バッジウォレット API のベースとなる URL                                                                                          | "https://chilowallet.example.org/api/v1/"  |
| NEXT_PUBLIC_CHILOWALLET_BASE_URL     | バッジウォレットのベースとなる URL                                                                                               | "https://chilowallet.example.org/"         |
| NEXT_PUBLIC_GOOGLE_TAG_ID            | Google Analytics に使用する Google タグ ID                                                                                       | なし                                       |
| NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL  | Shibboleth SP ログイン URL                                                                                                       | "https://shibboleth-sp.example.org/login"  |
| NEXT_PUBLIC_SHIBBOLETH_SP_LOGOUT_URL | Shibboleth SP ログアウト URL                                                                                                     | "https://shibboleth-sp.example.org/logout" |
| REVALIDATE_SECRET                    | ページの作り直しの指示（`/api/revalidate`）に付ける秘密の値。バックエンドの同名の変数と同じ値にする。空なら指示を受け付けない    | なし                                       |
| REVALIDATE_INTERVAL_SECONDS          | 前もって作るページ（トップ・お知らせ・固定ページ・機関ページ）を、指示がなくても作り直す間隔（秒）。指示が届かなかったときの保険 | `600`                                      |

[^yn]: [yn](https://github.com/sindresorhus/yn#readme)によって truly/falsy な値として解釈されます

> [!NOTE]
>
> NEXT_PUBLIC\_\* に始まる環境変数はビルド時に参照され、アプリケーションのコードに埋め込まれますが、JWT_VERIFICATION_KEY_BASE64・REVALIDATE_SECRET・REVALIDATE_INTERVAL_SECONDS 環境変数は実行時（`yarn start` あるいは `docker run`）に環境変数の指定が必要です。
>
> `frontend_build.sh`（`deploy.sh` から呼ばれます）でコンテナを起動する場合は、実行時の環境変数を `frontend/.env.runtime` に `KEY=VALUE` の形式で 1 行ずつ書いてください。このファイルがあれば `docker run --env-file` で渡されます。Git の管理対象外で、Docker イメージにも含まれません。値を引用符で囲まないでください（`docker run --env-file` は引用符を外しません）。

> [!TIP]
>
> JWT_VERIFICATION_KEY_BASE64 環境変数の値は Base64 エンコードする必要があります。`cat key.pub.pem | base64` のようなコマンドによって Base64 エンコードした鍵の値が得られます。

## 掲載情報（お知らせ・固定ページなど）

トップページの欄（ボタン・文章・バナー）、お知らせ、固定ページ、メニュー・フッターの並び、機関ページの画像と学習コンテンツ、ダッシュボード右側の案内は、管理画面で編集し、API から読みます。本文は Markdown で書き、HTML は表示しません。

トップ・お知らせ・固定ページ・機関ページは、前もって作っておくページです。はじめて開かれたときに作り、管理画面で保存したときにバックエンドからの指示（`/api/revalidate`）で作り直します。指示が届かなかったときも、`REVALIDATE_INTERVAL_SECONDS` の間隔で作り直します。メニュー・フッターは、すべてのページのデータを得る関数を `withLayoutProps`（`lib/site.ts`）で包んで渡します。

以前の `contents/` ディレクトリ（YAML・マークダウンのファイル）は使いません。今ある内容は、バックエンドの `server_import_contents.sh` で管理画面に移せます（`backend/README.md` を参照）。

## デプロイ（セルフホスティング）

動作環境を用意したのち、ベアメタル環境あるいは Docker 環境にて以下のコマンドを実行すると本番サーバーが起動します。

### ベアメタル環境

```shell
cat << EOL > .env # 環境変数の用意
> NEXT_PUBLIC_API_BASE_URL=<API のベースとなる URL>
> NEXT_PUBLIC_BASE_URL=<ベースとなる URL>
> NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL=<Shibboleth SP ログイン URL>
> EOL
yarn install --immutable # NPM パッケージのインストール
yarn build # アプリケーションのビルド
JWT_VERIFICATION_KEY_BASE64=xxx yarn start # 本番サーバーの起動
```

### Docker 環境

```shell
cat << EOL > .env # 環境変数の用意
> NEXT_PUBLIC_API_BASE_URL=<API のベースとなる URL>
> NEXT_PUBLIC_BASE_URL=<ベースとなる URL>
> NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL=<Shibboleth SP ログイン URL>
> EOL
docker build -t frontend -f ../Dockerfile.frontend .. # Docker イメージのビルド
docker run --env JWT_VERIFICATION_KEY_BASE64=xxx --rm -p 3000:3000 frontend # Docker コンテナの起動
```

詳細は [Next.js の公式ドキュメント](https://nextjs.org/docs/deployment#self-hosting)を参照してください。

## スクリプト

Yarn が提供するサブコマンドについては [Yarn の公式ドキュメント](https://yarnpkg.com/cli)を参照してください。

### `yarn build`

アプリケーションをビルドします。

### `yarn dev`

開発サーバーを起動します。

### `yarn format`

テキストファイルを整形します。

### `yarn lint`

静的コード解析します。

### `yarn start`

本番サーバーを起動します。

## バッジウォレット API 仕様の更新

OpenAPI 形式の API 仕様を chilowallet リポジトリから git subtree で取得しています。

<details>

<summary>初回のコマンド</summary>

実行済みなので参考情報として参照してください（実行不要です）。

```shell
$ git remote add chilowallet git@github.com:npocccties/chilowallet.git # chilowallet リモートリポジトリを追加
$ pushd .. # トップレベルで実施が必要
$ git subtree add --prefix frontend/chilowallet --squash chilowallet main # git subtree 追加
$ popd
```

</details>

更新するには、次のコマンドを実行してください。

```shell
$ git remote add chilowallet git@github.com:npocccties/chilowallet.git # chilowallet リモートリポジトリを追加（追加していなかった場合）
$ pushd .. # トップレベルで実施が必要
$ git subtree pull --prefix frontend/chilowallet --squash chilowallet main # git subtree 更新
$ popd
```
