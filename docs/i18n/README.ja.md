# OpenEternal

![OpenEternal](../../docs/assets/openeternal-lockup.svg)

[English](../../README.md) · [简体中文](README.zh-CN.md) · **日本語** · [Português (Brasil)](README.pt-BR.md) · [Français](README.fr.md) · [Русский](README.ru.md)

OpenEternal は、個人の記録をローカル環境で整理・検索するためのツールです。メモ、チャットのエクスポート、ファイルなどを根拠資料（evidence）として取り込み、出典をたどれる構造化された記述（claim）にまとめます。記述同士の関係はグラフに保存され、CLI、Web アプリ、AI エージェント向けのローカル MCP サーバーから検索できます。

OpenEternal はアルファ版で、ローカル環境での個人利用を想定しています。以下のクイックスタートではソースからビルドします。

![合成データを表示する OpenEternal Web アプリ](../../docs/assets/openeternal-demo.png)

標準の保存先は、お使いの端末上の SQLite データベース `~/.openeternal/db/openeternal.db` です。保存先がローカルであることと、処理がすべて端末内で完結することは別です。外部の LLM プロバイダーを設定すると、抽出などの処理に必要な入力がそのサービスに送信される場合があります。

## 主な機能

- ローカルファイル、テキスト、WeChat のエクスポートを取り込み、元の根拠を参照できる形で整理。
- LLM による記述の抽出、グラフによる関係の探索、矛盾候補の確認。
- CLI、FastAPI と React を使った Web アプリ（英語・中国語）、ローカルの標準入出力（STDIO）を使う MCP サーバー。
- データベースの状態確認、バックアップ、復元。

## クイックスタート

### Alpha リリースのインストール

変更不可の [GitHub v0.2.0 Alpha プレリリース](https://github.com/YuChen-06/OpenEternal/releases/tag/v0.2.0)から [wheel](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/openeternal-0.2.0-py3-none-any.whl) と [SHA256SUMS](https://github.com/YuChen-06/OpenEternal/releases/download/v0.2.0/SHA256SUMS) をダウンロードします。ダウンロード先で Python 3.11 以上の新しい仮想環境を有効にし、wheel のハッシュ値を計算します。

```sh
python -m pip hash openeternal-0.2.0-py3-none-any.whl
```

SHA-256 が `SHA256SUMS` の wheel の値（`cbcccdc8687734e1ca8412f67e94abeb0da76658f40e84dca2dfedddbcde891a`）と一致したら、ローカルの wheel をインストールします。

```sh
python -m pip install "./openeternal-0.2.0-py3-none-any.whl[web,mcp]"
openeternal --help
```

CLI のみを使う場合は `[web,mcp]` を省略できます。`web` を指定すると `openeternal serve` で同梱の Web アプリが起動します。`mcp` を指定すると `openeternal mcp serve` でローカルの STDIO サーバーが起動します。

### ソースからのインストール（開発向け）

Python 3.11 以上、[uv](https://docs.astral.sh/uv/)、Node.js 24 LTS（24.x 系列の 24.15.0 以上）と npm が必要です。Node.js と npm は Web フロントエンドのビルドに使います。新しくチェックアウトしたリポジトリのルートで、デモ専用のシェルを開いて実行してください。

```bash
cd web && npm ci && npm run build && cd ..
uv sync --locked --extra web --extra mcp

DEMO_DIR="$(mktemp -d "$PWD/.openeternal-demo.XXXXXX")" || exit 1
trap 'rm -rf "$DEMO_DIR"' EXIT
mkdir "$DEMO_DIR/home" || exit 1
export HOME="$DEMO_DIR/home"
unset OPENETERNAL_QDRANT_PATH OPENETERNAL_LOCAL_MEDIA_CURSOR_PATH OPENETERNAL_MCP_CONFIG_PATH
export OPENETERNAL_DATA_DIR="$DEMO_DIR"
export OPENETERNAL_DB_PATH="$DEMO_DIR/db/openeternal.db"
uv run openeternal init --demo
uv run openeternal claim list --json
OPENETERNAL_ENV=development uv run openeternal serve --host 127.0.0.1
```

開発モードでは通常の API ルートの Bearer 認証が省略されます。デモはループバックアドレスで実行し、サンプルデータだけを使用してください。デモ用のシェルを終了すると一時ディレクトリが削除されます。

アップロードと非公開ファイルへのアクセスには、開発モードでも本番モードでも有効な Bearer トークンが必要です。ブラウザーアプリには API キーの入力機能がないため、これらのファイル用ルートと、本番モードのすべての保護された API ルートには、Bearer トークンを送信できる API クライアントを使用してください。

結論の一覧は 1 行に 1 個の JSON オブジェクトを出力します（JSON Lines）。`init` はデータベースの構造だけを初期化します。サンプルデータを追加するには `--demo` を指定してください。`--no-demo` も引き続き使用できます。起動後、Web アプリは <http://127.0.0.1:8000>、API ドキュメント（Swagger）は <http://127.0.0.1:8000/docs> で開けます。終了するには、サーバーを起動したターミナルで `Ctrl+C` を押します。

[Docker の手順](../../README.md#docker-optional)もあります。既定ではループバックアドレスにのみ公開し、専用の Docker ボリュームを使用します。画面を試す場合は、サンプルデータを使う開発モードの手順を参照してください。

## ドキュメント

- [ドキュメント一覧](../README.md) と [使用ガイド](../USAGE.md)
- [アーキテクチャの概要](../architecture/overview.md)
- [MCP のセットアップ](../mcp_setup.md) と [ツール一覧](../mcp_tools.md)
- [変更履歴](../CHANGELOG.md)
- [コントリビューションガイド](../../CONTRIBUTING.md) と [MIT ライセンス](../../LICENSE)
- Web で使用するサードパーティ製コンポーネントと素材の[ライセンス表記](../../web/public/THIRD_PARTY_NOTICES.txt)
