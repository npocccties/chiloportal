# 実行環境
* Docker
* Django

# 開発環境
* Visual Studio Code

# Visual Studio Code
## 環境構築手順

1. Docker および Docker Compose をインストール  
1. Visual Studio Code に拡張機能「Dev - Containers」をインストール  
1. `.env.localhost`を複製し、複製したファイルを`.env`にリネーム  
1. 表示 ⇒ コマンドパレット で「Remote-Containers: Open Folder in Container...」を選択し、backendフォルダを選択  

## デバッグ方法
### バックエンドAPI
1. 実行とデバッグで「Backend API」を選択し、デバッグの開始を押下
1. ブラウザから http://localhost/api/v1/swagger/ を参照する
1. 該当のAPIを開いてから、「Try it out」を押下
1. 必要に応じてパラメータ入力を行う
1. 「Execute」を押下し、期待する値が得られているか確認する

### インポートコマンド
1. 実行とデバッグで「Import command」を選択し、デバッグの開始を押下  
   * バッジを取得するURLは `.vscode/launch.json` にて定義しているので、適宜変更してください

## テスト方法
1. 実行とデバッグで「Unit Test」を選択し、デバッグの開始を押下し、エラーがないことを確認  
   * エラーがあればエラー発生箇所を修正してください  
   * インポートコマンドの単体テスト：`chiloportal/tests/commands/*.py`
   * バックエンドAPIの単体テスト：`chiloportal/tests/views/*.py`

## 備考
### 依存パッケージの更新
直接使うパッケージは `requirements.in`（本番用）と `requirements-dev.in`（開発・テスト用）に書きます。`requirements.txt` と `requirements-dev.txt` は、そこから依存も含めてすべての版を固定したものです。本番のイメージには `requirements.txt` だけを入れます。

1. `requirements.in` / `requirements-dev.in` の版を書き換える（パッケージを足すときもここに書く）
1. backend ディレクトリで下記を実行し、固定した一覧を作り直す
   ```
   docker run --rm -v "$PWD":/w -w /w python:3.13-slim sh -c '
     pip install -q -r requirements.in && pip freeze > /tmp/prod.txt &&
     pip install -q -r requirements-dev.in && pip freeze > /tmp/all.txt &&
     { sed -n 1,2p requirements.txt; cat /tmp/prod.txt; } > requirements.txt.new &&
     { sed -n 1,2p requirements-dev.txt; grep -vxFf /tmp/prod.txt /tmp/all.txt; } > requirements-dev.txt.new &&
     mv requirements.txt.new requirements.txt && mv requirements-dev.txt.new requirements-dev.txt'
   ```
1. テストを実行して確認する

### 単体テストのカバレッジ取得
1. 下記コマンド実行  
   ```
   pytest --cov --cov-branch --cov-report=term-missing --cov-report=html --ignore=chiloportal/tests/views/dev_server
   ```
   * `htmlcov/index.html` にカバレッジを出力します  
   * 上記 html の coverage 列（カバレッジ：網羅率）は C0（命令網羅）とC1（分岐網羅）を含みます  
1. カバレッジを確認して必要に応じてテストコードを追加
1. 再度、カバレッジを出力する

### サーバー環境のDBをローカルで再現
1. サーバー環境でDBのバックアップが行われると `/var/chiloportal.dump` が生成されるので、それをローカルの `backend` 配下にコピーしたうえで、下記を実行してください。
  ```
  pg_restore --clean -h db -p 5432 -d develop -U postgres -v < chiloportal.dump
  ```


# 開発サーバー（または本番サーバー）
## 環境構築手順

1. 下記をインストール
   * Docker
   * Docker Compose (v2)
   * Git  
1. 適当なディレクトリへ移動
   ```
   cd /opt
   ```
1. chiloportal のソースを取得
   ```
   git clone https://github.com/npocccties/chiloportal.git
   ```
   * 既にディレクトリが存在するならば `sudo rm -rf chiloportal` にて削除してください
1. 環境変数を定義した `.env` を backend ディレクトリに配置
   * 開発サーバー：
      * `sudo cp chiloportal/backend/.env.dev-server chiloportal/backend/.env`
      * 上記 `.env.dev-server` の `ALLOWED_HOSTS` には実在しないドメインを記載していますので、実在するドメインに変更してください
   * 本番サーバー：
      * `sudo cp .env.production chiloportal/backend/.env`
      * 上記 `.env.production` は Public リポジトリに登録せずに Private リポジトリ等で管理してください
1. WEBサーバーの定義を行った `nginx.conf` を backend ディレクトリに配置
   * Let's Encrypt（無料SSL証明書）を使用する場合：
      * `sudo cp chiloportal/backend/nginx.dev-server.conf chiloportal/backend/nginx.conf`
   * 商用のSSL証明書を使用する場合：
      * `sudo cp chiloportal/backend/nginx.production.conf chiloportal/backend/nginx.conf`
   * 複製した `nginx.*.conf` ファイルに設定変更を行う場合は、別途管理を行い、それを原本としてください。
1. chiloportal/backend へ移動
   ```
   cd chiloportal
   ```
1. `*.sh` に権限付与
   ```
   sudo chmod 755 *.sh
   ```
1. デプロイ
   ```
   ./server_start.sh
   ```
   * 権限付与後の `server_start.sh` は何度でも実行可能です
1. バッジの取り込み  
   管理画面の「2-2 バッジの手動取り込み」で、バッジの URL を入れるか、CSV をアップロードして取り込みます。登録済みのバッジは、「1-1 バッジの掲載情報の設定」の一覧で選んで「Moodle から再取り込みする」で再取り込みできます。詳しくは「管理画面」の「バッジの取り込み」を参照してください。
   * 取り込みは、裏で動く取り込みのコンテナ（`worker`）が順に処理します。`server_start.sh` で一緒に起動します
   * 取り込んだバッジとスタンプの画像は `IMAGE_DIR` に保存され、nginx が `/images/` で配信します。フロントエンドを作り直す必要はありません
   * サーバーで1件だけ取り込むときは、コマンドも使えます（「動作確認」の「インポートコマンド」）

1. 備考  
   コンテナ起動  
   ```
   chiloportal/backend/server_start.sh
   ```

   コンテナ停止  
   ```
   chiloportal/backend/server_stop.sh
   ```
   * DBが `/var/chiloportal.dump` にバックアップされます  

   コンテナ再起動  
   ```
   chiloportal/backend/server_restart.sh
   ```
   * `server_stop.sh` と `server_start.sh` を呼びます
   * コードを更新した（`git pull`）ときも、これで起動し直します。`docker compose up -d` だけでは、動いている `app`・`worker` は前のコードのままです

   DBのデータはvolumeによって保持されますが、万が一復元が必要な場合は後述のDBリストアコマンドを実行してください。

   DBバックアップ  
   ```
   chiloportal/backend/server_db_backup.sh
   ```
   * DBが `/var/chiloportal.dump` にダンプ出力されます  
   * 上記ファイルは、環境変数 `DUMP_BACKUP_DIR` のディレクトリへ .tar.gz 形式で圧縮および格納されます
   * 古い圧縮ファイルは削除されます（環境変数 `DUMP_BACKUP_COUNT` で保持する期間を日数で指定）
   * 続けて、画像のバックアップ（`server_media_backup.sh`）も実行します

   画像のバックアップ  
   ```
   chiloportal/backend/server_media_backup.sh
   ```
   * 管理画面でアップロードした画像（`backend/media`）を、`DUMP_BACKUP_DIR` に `chiloportal-media_{yyyyMMdd}.tar.gz` として控えます。保持する日数は DB と同じです
   * DB のバックアップ（`server_db_backup.sh`。`server_stop.sh`・`server_restart.sh` と、下記の cron から呼ばれる）のときに一緒に実行されます。画像だけを控えたいときは、このスクリプトを直接実行します。戻すときは、このファイルを `backend` で展開します
   
   DBリストア  
   ```
   chiloportal/backend/server_db_restore.sh
   ```
   * `/var/chiloportal.dump` にあるバックアップデータをもとにDBをリストア（復元）します  

   全てのコンテナログの確認  
   ```
   docker compose logs -f
   ```
   * -f の後ろにコンテナ名（appやdb等）を入れると該当コンテナのみのログが見れます  

   管理者作成  
   ```
   docker compose exec app python /workspace/manage.py createadmin {eppn} --superuser
   ```
   * 管理画面に学認でログインする最初の全体管理者を、eppn で登録します（パスワードは設定しません）。詳しくは「管理画面」を参照してください  

## 動作確認
### バックエンドAPI
1. ブラウザから https://portal.example.org/api/v1/swagger/ にアクセス
1. 該当のAPIを開いてから、「Try it out」を押下
1. 必要に応じてパラメータ入力を行う
1. 「Execute」を押下し、期待する値が得られているか確認する

### インポートコマンド
1. インポート実行  
   ```
   docker compose exec app python /workspace/manage.py import_badge --url={バッジの取得URL (*1)} --pcid={ポータル独自カテゴリの主キー}
   ```
   例
   ```
   docker compose exec app python /workspace/manage.py import_badge --url=https://lms.example.org/badges/badge_json.php?id=41 --pcid=1
   ```
   * (*1) バッジの取得URL: `Moodle` にあらかじめ登録しているバッジのJSONを取得するためのURLです
1. バッジIDの確認  
   インポート実行するとコンソールに処理経過が出力され、最後に「wisdom_badge.id: {バッジID}」と出力されるので、そのバッジIDをもとに関連データを作成してください。   
   出力例：
   ```
   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
   wisdom_badge.id: 1
   ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
   ```


# 管理画面
管理画面（`/admin/`）には、ポータルと同じ学認のログインで入ります。ID・パスワードでのログインはありません。管理ユーザーは、学認の eppn をユーザー名にして登録します。

* 全体管理者：すべての機関とポータル全体の設定を操作できます
* 機関管理者：担当機関（バッジ発行機関の「機関管理者」）のバッジ・機関ページ・お知らせだけを操作できます

メニューは、管理する対象ごとの分類（1〜8）と、番号付きの「対象＋操作」の名前で並びます（`chiloportal/admin_menu.py`）。番号は役割で変わりません。機関管理者には 1〜3 の分類（1-1〜3-2）だけが出ます。開いた画面の見出しの下に、その画面でできることを出します。トップの「やること」には、公開待ちのバッジ・取り込み候補・対応づけていない組み合わせの件数（開いた人の範囲）を出します。

1. 最初の全体管理者を登録する（サーバー上で実行）
   ```
   docker compose exec app python manage.py createadmin {eppn} --superuser
   ```
1. 2人目からは、全体管理者が管理画面の「8-1 管理ユーザーの登録・停止」で eppn を登録し、役割と担当機関を指定します。停止するときは「有効」を外します
1. 登録されていない人が学認でログインして管理画面を開くと、その人の eppn が表示されます。その eppn で登録してください

全体管理者は、ほかに次を設定できます。

* 6-2 ラベルの種類の設定：バッジ名の横に出す目印（表示する文字と色）。機関管理者は、担当機関のバッジにラベルを付けられます
* 6-3 NEW 表示期間・並び順の初期値の設定：「NEW」を出す日数（公開した日から数える）と「NEW」の色、バッジ一覧の最初の並び順、教員育成指標を出すか（外すと、「研修コースを探す」のサイドメニュー・教員育成指標の一覧・バッジの詳細の「認定している教育委員会を見る」に出さない。データは消さない）
* 6-1 カテゴリの設定：「サイドメニューで目立たせる」にしたカテゴリは、「研修コースを探す」のサイドメニューで「カテゴリ」の一覧から外し、単独の項目として出します
* 5-2 固定ページ・フッターの編集：固定ページ（`/文字列`）の本文と、メニュー・フッターに並べる固定ページ・外部リンクとその順番。「研修コースを探すのサイドメニュー」で、マニュアルなどのリンクをサイドメニューの先頭（「すべてのコース」の上）か最後（教員育成指標の下）に出せます
* 5-1 トップページの編集：「研修コースを探す」の下に並べるボタン、文章、バナー
* 5-3 ダッシュボードの案内の編集：ダッシュボード右側の見出しと本文（「お知らせ」の欄は自動で出ます）
* 3-2 お知らせの編集：全体向けのお知らせ

機関管理者は、担当機関について次を編集できます（全体管理者はすべての機関について編集できます）。

* 3-1 機関ページの編集：ロゴ・背景画像・学習コンテンツ
* 3-2 お知らせの編集：機関ページに出すお知らせ

本文は Markdown で書きます。HTML は表示しません。保存すると、ポータルの該当するページが作り直されます。

アップロードした画像（バッジの表示用の画像、機関のロゴ・背景画像、トップのバナー）は `backend/media` に保存され、nginx が `/media/` で配信します。スクリプトや外部への参照を含む SVG は、アップロードのときに受け付けません。

## バッジの取り込み
管理画面の「2-2 バッジの手動取り込み」で、Moodle のバッジを取り込みます。取り込みは裏で動く取り込みのコンテナ（`worker`）が順に処理し、進み具合と結果（新規・更新・変更なし・エラーと理由）を「2-3 取り込み結果の確認」に出します。実行者と日時も残ります。

* URL：バッジの JSON の URL（例：`https://lms.example.org/badges/badge_json.php?id=1`。Moodle 5.2 以降は `https://lms.example.org/badges/json/badge.php?id=1`）を1つ入れます。カテゴリも選べます。Moodle 5.2 以降に `badge_json.php` の URL を入れても、バッジの JSON に読み替えます
* CSV：1行ごとに「バッジの URL,カテゴリの ID」（カテゴリの ID は省略できる。ヘッダーなし、UTF-8）。1回に 1000 件まで。`#` で始まる行は読みません
  ```
  https://lms.example.org/badges/badge_json.php?id=19,101
  https://lms.example.org/badges/badge_json.php?id=20
  ```
* 再取り込み：管理画面の「1-1 バッジの掲載情報の設定」の一覧で選び、「Moodle から再取り込みする」を実行します
* 取り込み対象から除外：「1-1 バッジの掲載情報の設定」の一覧で「取り込み対象から除外する」を実行すると、再取り込みや取り込みで更新しなくなります。Moodle との連携でも、再取り込みと非表示の連動をしません（ポータルの表示は変わりません）。スタンプはバッジの一部なので、一緒に更新しなくなります
* 新しく取り込んだバッジは「ポータル非表示」で登録されます。内容を確かめて公開にしてください
* 再取り込みで更新するのは、名前・説明・画像・スタンプなど Moodle から来る項目だけです。表示用の画像・カテゴリ・ラベル・公開状態など、ポータルで設定した項目は残します（カテゴリが未設定のバッジだけ、指定したカテゴリを設定します）
* バッジの担当機関は、バッジの issuer.name と issuer.url の組み合わせで決まります。初めての組み合わせは「4-2 組み合わせの対応づけ」に対応づけ待ちとして登録されるので、バッジ発行機関に対応づけてください
* 機関管理者は、担当機関に割り当てた Moodle のバッジだけを取り込めます。全体管理者が「4-1 接続先の Moodle の登録」で、Moodle の名前・URL と、その Moodle を使うバッジ発行機関を登録してください（全体管理者はどの URL でも取り込めます）。機関管理者が見られるのは、自分が依頼した取り込みだけです
* 取り込みが「待ち」のまま始まらないときは、取り込みのコンテナが動いているか確かめてください（`docker compose ps worker`、ログは `logs/import_badge.log`）
* 取り込みのコンテナは1つで動かす想定です。止まったときは、次に起動したときに、15 分以上進んでいない取り込み中の依頼を残りから続けます
* 取り込みでは、指定した URL の Moodle（同じホストとポート）からだけ、バッジ・スタンプ・画像を取ってきます。リダイレクト先も同じです。バッジの ID（JSON の `id`）も、その Moodle のものでなければ取り込みません
* 機関管理者は、担当機関のバッジしか再取り込みできません（ほかの機関のバッジや、担当機関が決まっていないバッジは全体管理者が取り込みます）
* Moodle を 5.2 以降に上げると、バッジの ID（JSON の `id`）の形が変わります。再取り込みすると、同じバッジとして今の形の ID に更新します

## Moodle との連携
Moodle にプラグイン [local_chiloportal](https://github.com/npocccties/moodle-local_chiloportal) を入れると、ポータルが Moodle に問い合わせて、次のことを行います。

* 取り込める能力バッジを「2-1 取り込み候補からの取り込み」に候補として出す。選んで「選んだバッジを取り込む」で取り込む（機関管理者は、担当機関に割り当てた Moodle の候補だけ）
* Moodle で変わったバッジ（スタンプ・関連づけ・クライテリアの文の変更を含む）を再取り込みする
* Moodle で無効・削除になったバッジを「ポータル非表示（Moodle で無効・削除）」にする。Moodle で有効に戻ったら「ポータル非表示」に戻す（公開し直すのは管理者）
* 「自動で取り込む」にした Moodle では、まだ取り込んでいない有効な能力バッジを取り込む（ポータル非表示・カテゴリなしで入るので、公開は管理者が行う）
  * 既定は「候補に出すだけ」です。取り込んだバッジは管理画面で削除できないので、試しに作ったバッジなどを入れたくない Moodle では候補から選び、能力バッジをすべてポータルで扱う Moodle では「自動で取り込む」にします

設定の手順：
1. サーバーの環境変数 `MOODLE_TOKEN_KEY` に、トークンを暗号化する鍵を設定し、`app` と `worker` を起動し直します（「環境変数」を参照）
2. Moodle にプラグインを入れ、プラグインの README の手順でトークンを作ります
3. 管理画面の「4-1 接続先の Moodle の登録」で、トークンを入れ、「定期の問い合わせ」をオンにして時刻（毎日、日本時間）を決めます。Moodle を何台も登録するときは、時刻を少しずつずらすと取り込みが重なりません
4. 「保存して今すぐ問い合わせる」で、つながるか確かめます。結果は「4-1 接続先の Moodle の登録」の一覧の「最後の問い合わせ」と、「2-3 取り込み結果の確認」に出ます

補足：
* 問い合わせは、取り込みのコンテナ（`worker`）が時刻になったら行います。コンテナが止まっていて時刻を過ぎたときは、動き出したときに1回だけ問い合わせます
* 問い合わせが失敗したとき（つながらない、トークンが無効、プラグインが古い、一覧を最後まで受け取れない、など）は、ポータルのバッジを何も変えません。理由を「最後の問い合わせ」に出し、次の日の時刻にまた問い合わせます。取り込んだバッジがあるのに Moodle が1つもバッジを返さないときも、設定の誤りとみなして失敗にします
* 初めての問い合わせでは、その Moodle から取り込んであるバッジを一度すべて再取り込みします
* トークンは暗号化して DB に置き、画面には末尾の4文字だけを出します。鍵を替えたり、なくしたりしたときは、トークンを読めなくなるので、各 Moodle のトークンを入れ直してください（「最後の問い合わせ」とトークンの欄に「入れ直しが必要」と出ます）
* 問い合わせの通信は、登録した Moodle の URL にだけ送ります。転送（リダイレクト）はたどりません。URL が転送されると失敗になるので、登録した URL を確かめてください

## 以前の静的コンテンツを移す
以前は、お知らせ・固定ページ・トップの欄・機関ページの設定を、フロントエンドの `contents/` ディレクトリ（YAML・マークダウンのファイル）と `public/` の画像で管理していました。今ある内容は、次のコマンドで管理画面に移せます。新しい版に上げて `server_start.sh` を実行したあと、フロントエンドを作り直す前に実行してください（フロントエンドは `contents/` を読まなくなるので、移すまではお知らせなどが表示されません）。

```
sh server_import_contents.sh --logo-path {機関のロゴのパス}
```

* `--logo-path` には、フロントエンドの環境変数 `NEXT_PUBLIC_BADGES_ISSUER_IMAGE_PATH` に設定していた値を指定します（設定していなかった場合は `issuer/image.png`）。各機関の URL にこのパスを足した画像を取ってきて、ロゴにします。取れなかった機関は表示されるので、管理画面でアップロードしてください
* 読むのは、拡張子がちょうど `.md`・`.yml`・`.yaml` のファイルだけです。名前に日付などを付けた控えのファイルは読みません
* 以前のフロントエンドは、`contents/` にマークダウン（または YAML）が1つもないと、代わりに `frontend/examples/` のものを表示していました。そうした環境では、更新前の版から `examples/` を取り出して `--examples` で指定します（新しい版では `examples/` は消えています）。`examples/` を書き換えていた場合は、取り出したフォルダに書き換えたファイルを上書きしてから指定してください
   ```
   mkdir -p /tmp/old-examples
   git -C .. archive {更新前のコミット} frontend/examples | tar x -C /tmp/old-examples
   sh server_import_contents.sh --examples /tmp/old-examples/frontend/examples --logo-path {機関のロゴのパス}
   ```
* 何度実行しても同じ結果になります（`contents/` の内容で上書きし直します）。`contents/` にないお知らせなどは消しません
* トップの欄（`type: custom`）に HTML を使っている場合は移しません。管理画面の「5-1 トップページの編集」で、ボタン・文章・バナーに分けて入れてください
* 本文に HTML を使っているお知らせ・固定ページは、そのまま移しますが、HTML の部分はポータルに表示されません。コマンドがファイルの名前を表示するので、管理画面で Markdown に直してください
* 移したあとも、`contents/` と `public/` の画像は消さずに残しておくと、やり直せます

# 環境変数
|環境変数名|説明|備考|
|:--|:--|:--|
|SECRET_KEY|Django で使用される署名用の秘密鍵|-|
|DB_HOST|DBのホスト名|docker-compose.*.yml に記載されている`db`がホスト名|
|DB_NAME|DB名|-|
|DB_USER|DBのユーザ名|-|
|DB_PASS|DBのパスワード|-|
|DEBUG|デバッグ機能|デバッグ用で例外発生時のエラー内容が参照できるようになる<br>`True`: 有効 ※動作確認用<br>`False`: 無効 ※本番リリース用|
|ALLOWED_HOSTS|公開ホスト名|本番リリースする際は本番サーバーのホスト名を設定してください|
|LOGGER_LEVEL|ロガーレベル|ログファイルの出力基準で以下を指定可能<br>`DEBUG`/`INFO`/`WARNING`/`ERROR`/`CRITICAL`|
|IMAGE_DIR|画像ファイルの公開ディレクトリ（相対パス指定）|-|
|JUDGE_BADGE|バッジ判定方法|`version`:<br>JSONのversionフィールド値の末尾がwisdomならばバッジとみなす<br>※本番リリース用<br><br>`alignments`:<br>JSONにalignmentsがあればバッジとみなす<br>※動作確認用|
|PER_PAGE|1ページあたりのデータ数|APIのクエリパラメータとしてページ番号(page_number)が指定可能な場合、同APIの1ページあたりのデータ数|
|SSL_CERTS_DIR|サーバー証明書の配置ディレクトリ|・ディレクトリの末尾には `/` は付与しないこと<br>・本番環境では下記の命名でファイルを配置しておくこと<br>　`signed.crt`: サーバー証明書<br>　`domain.key`: サーバー証明書の秘密鍵|
|LETS_ENCRYPT|無料のSSL証明書の要否|無料のSSL証明書を使用するか否か<br>`true`: 使用する ※動作確認用<br>`false`: 使用しない ※本番リリース用|
|DUMP_BACKUP_DIR|DBの圧縮ファイルのバックアップディレクトリ（絶対パス指定）|DBバックアップを実行すると `/var/chiloportal.dump` をダンプ出力するが、そのダンプファイルを下記命名で圧縮したうえで左記ディレクトリに格納する<br>`chiloportal.dump_{yyyyMMdd}.tar.gz`|
|DUMP_BACKUP_COUNT|DBの圧縮ファイルの保持日数|・保持日数を経過したDBの圧縮ファイルは削除される (例)1週間、保持したい場合は `7` を指定する<br>・削除の契機は、DBバックアップの実行時<br>・起点は昨日|
|REVALIDATE_URL|ポータルのページの作り直しを指示する URL|管理画面でバッジや機関を保存したときに、機関ページを作り直すようフロントエンドに指示する<br>例：`http://frontend:3000/api/revalidate`（同じ Docker ネットワークのフロントエンド）<br>空なら指示しない（フロントエンドが `REVALIDATE_INTERVAL_SECONDS` ごとに作り直すまで反映されない）|
|REVALIDATE_SECRET|ページの作り直しの指示に付ける秘密の値|フロントエンドの `REVALIDATE_SECRET` と同じ値にする。推測されにくい長い値にすること（例：`openssl rand -hex 32` の出力）|
|JWT_VERIFICATION_KEY_BASE64|学認の SP が発行する session_cookie（JWT）の署名を検証する公開鍵|管理画面のログインに使う。フロントエンドの同名の変数と同じ値（PEM 形式の公開鍵を Base64 にしたもの）|
|SHIBBOLETH_SP_LOGIN_URL|学認の SP のログイン URL|ログインしていない人が管理画面を開いたときの移動先。フロントエンドの `NEXT_PUBLIC_SHIBBOLETH_SP_LOGIN_URL` と同じ値|
|SHIBBOLETH_SP_LOGOUT_URL|学認の SP のログアウト URL|管理画面でログアウトしたときの移動先。フロントエンドの `NEXT_PUBLIC_SHIBBOLETH_SP_LOGOUT_URL` と同じ値|
|JWT_DEBUG_VALUE|開発用の JWT|`DEBUG` が `True` のときだけ、session_cookie がなければこの値を使う（ローカルでの動作確認用）|
|MOODLE_TOKEN_KEY|Moodle のトークンを暗号化する鍵|管理画面の「4-1 接続先の Moodle の登録」に入れたトークンを、この鍵で暗号化して DB に置く。次で作った値を設定する（1つだけ）<br>`docker compose exec -T app python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`<br>替えたら各 Moodle のトークンを入れ直す。空ならトークンを保存できない（Moodle との連携を使わないなら空でよい）|
|BCRYPT_SALT|成長段階のパスワードのハッシュ値のソルト<br>※値はシングルクォートで囲う形で設定してください。例: BCRYPT_SALT='$2a$12$aqYLqFynQDdDs5CeyIcKFO'|-|


# DBの確認
## ローカル環境
1. SQLクライアントツールから参照
   * サーバー名: 127.0.0.1
   * データベース名: develop
   * ユーザID/パスワード: postgres
   * ポート番号: 5433
   * DB: PostgreSQL

## 開発サーバー
1. SQL文の実行（下記はSELECT文を記載しています）
   ```
   cd chiloportal/backend
   docker compose exec db sh
   psql -d develop -U postgres
   select * from consumer;
   quit
   exit
   ```

# 成長段階のパスワードのハッシュ値の生成に使用するためのソルト生成
1. 以下のスクリプトの 'pass' の文字列を任意のパスワードに差し替え、app コンテナで実行してください。※python が実行できる環境であれば app コンテナで実行する必要はありませんが、「pip install bcrypt」で bcrypt をインストールしてください。
   ```
   python
   import bcrypt
   salt = bcrypt.gensalt(rounds=12, prefix=b'2a')
   print(salt.decode('utf-8'))
   ```
1. スクリプト実行後、以下のような文字列が出力されるのでソルトとしてご使用ください。（環境変数：BCRYPT_SALT に使用 値はシングルクォートで囲って設定すること）
   ```
   $2a$12$aqYLqFynQDdDs5CeyIcKFO
   ```
   既にソルト作成済みの場合、1. の bcrypt.gensalt の行を以下に差し替えてください。
   ```
   salt = '$2a$12$aqYLqFynQDdDs5CeyIcKFO'.encode('utf-8')
   ```
1. 前述のソルトをもとに、以下のスクリプトを実行してください。
   ```
   hashedPassword = bcrypt.hashpw('pass'.encode(), salt)
   print(hashedPassword.decode('utf-8'))
   ```
1. スクリプト実行後、以下のような文字列が出力されるのでパスワードのハッシュ値としてご使用ください。
   ```
   $2a$12$aqYLqFynQDdDs5CeyIcKFOKis5Bq7Slv6bYYNQfQCIzbuqvMNoX1W
   ```

# Django の管理画面
ブラウザから下記のURLを参照
## ローカル環境
http://localhost/admin
* ローカル環境で管理者を使用することはないと思いますが、使用する場合は 開発サーバー ⇒ 環境構築手順 ⇒ 備考 ⇒ 管理者作成 を参照し、管理者を作成しておいてください

## 開発サーバー
https://portal.example.org/admin

* SQLを使用せずとも Django の管理画面からデータを作成することは可能です（1件毎の手入力となりますので効率は下がります）
* 特定のIPアドレスからのみ Django の管理画面にアクセスしたい場合は `nginx.*.conf` の `allow` と `deny` のコメントを外し、`allow` の `xxx.xxx.xxx.xxx` にグローバルIPアドレスを設定し、`server_restart.sh` を実行してください

# ログファイル
ログファイルのファイルサイズが 100MB に達するとバックアップを行い、7世代分を保持します。  
1. バックエンドAPI
   ```
   chiloportal/backend/logs/backend_api.log
   ```
1. インポートコマンド
   ```
   chiloportal/backend/logs/import_badge.log
   ```

# 補足
## Visual Studio Code
### コード整形
* black
### 静的解析ツール
* mypy
### テストフレームワーク
* pytest

## 開発サーバー
### サーバー構成
* WEBサーバー: Nginx
* WSGIサーバー: gunicorn
* APIサーバー: Django REST framework
* DBサーバー: PostgresSQL
### SSL証明書
* Let's Encrypt（無料SSL証明書）
### DBの日次バックアップ
* `crontab -e` コマンドで夜間にバックアップを行う
* cron 式は以下の通り
   ```
   0 4 * * * /opt/chiloportal/backend/server_db_backup.sh
   ```
* 画像（`backend/media`）のバックアップも、`server_db_backup.sh` から一緒に実行されます

## 本番サーバー
### サーバー構成
* 開発サーバーに準ずる
### SSL証明書
* 商用利用
* 環境変数 `SSL_CERTS_DIR` のディレクトリにあらかじめ下記のファイルを配置してください
  * `signed.crt`: サーバー証明書
  * `domain.key`: サーバー証明書の秘密鍵
