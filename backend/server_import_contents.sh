#!/bin/sh
# フロントエンドの contents/（静的コンテンツ）と public/ の画像を、管理画面の掲載情報に移す。
# 新しい版に上げて server_start.sh を実行したあと、フロントエンドを作り直す前に、1回実行する。
# 何度実行しても同じ結果になる（contents/ の内容で上書きし直す）。
#
# 使い方：
#   sh server_import_contents.sh [--examples <フォルダ>] [--logo-path <パス>]
#   --examples：以前の frontend/examples のフォルダ（新しい版では消えているので、更新前の版から取り出しておく）。
#               contents/ にマークダウン（YAML）がなく、examples/ の内容を表示していた環境で指定する。
#               以前のフロントエンドと同じく、contents/ にないものだけ examples/ から読む。
#               必ず最初に指定する。
#   --logo-path：今の機関のロゴの場所（フロントエンドの .env の NEXT_PUBLIC_BADGES_ISSUER_IMAGE_PATH の値）。
#                付けると、各機関の URL にこのパスを足した画像を取ってきて、ロゴにする。
echo $0
# --examples のフォルダは、実行した場所から見たパスで受け取る（下で cd する前に絶対パスにする）
EXAMPLES=""
if [ "$1" = "--examples" ]; then
    if [ ! -d "$2" ]; then
        echo "$2 がないため、処理を続けられません。"
        exit 1
    fi
    EXAMPLES=$(cd "$2"; pwd)
    shift 2
fi
DIR=$(cd $(dirname $0); pwd)
echo $DIR
cd $DIR
CONTENTS="$DIR/../frontend/contents"
PUBLIC="$DIR/../frontend/public"
if [ ! -d "$CONTENTS" ]; then
    echo "${CONTENTS} がないため、処理を続けられません。"
    exit 1
fi
if [ -n "$EXAMPLES" ]; then
    docker compose run --rm -T \
        -v "$CONTENTS:/import/contents:ro" \
        -v "$PUBLIC:/import/public:ro" \
        -v "$EXAMPLES:/import/examples:ro" \
        app python /workspace/manage.py import_contents /import/contents --public /import/public --examples /import/examples "$@"
else
    docker compose run --rm -T \
        -v "$CONTENTS:/import/contents:ro" \
        -v "$PUBLIC:/import/public:ro" \
        app python /workspace/manage.py import_contents /import/contents --public /import/public "$@"
fi
