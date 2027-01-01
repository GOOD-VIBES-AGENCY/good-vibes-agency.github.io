# GOOD VIBES AGENCY サイト

このリポジトリは https://goodvibesagency.tokyo/ の配信元です。GitHub Pages が `main` のルートをそのまま公開します。

`/gva-ugc-lp/` や `/gva-kuchikomi-lp/` は別リポジトリの Pages で、このリポジトリのファイルではありません。

## COLUMN記事の追加

1. `content/column/posts/<slug>/` を作る。`<slug>` は半角英小文字・数字・ハイフン。
2. 同じフォルダに `index.md` と画像を置く。先頭は次の形式。

```md
---
title: 記事タイトル
date: 2027-01-01
updated: 2027-01-01
description: 一覧と検索結果に出す概要
thumbnail: thumb.jpg
sample: false
draft: false
---

本文。画像は `![説明](figure.jpg)` と書く。

## よくある質問

### 質問文
回答文。
```

目次は本文の `##` 見出しから自動で作ります。`## よくある質問` 以下の `###` が質問、続く文章が回答です。

3. ビルドする。

```bash
python3 tools/build_column.py
```

4. 生成された `column/` と `sitemap.xml` を確認してコミットする。

## サンプル記事

確認用サンプルは `content/column/posts/sample-column/` に1本だけあります。`sample: true` の記事は常に noindex で、サイトマップにも入りません。

本番で記事0本にする、またはサンプルを隠す場合:

```bash
python3 tools/build_column.py --production
```

または `content/column/config.json` の `includeSamples` を `false` にしてからビルドします。

マージ前にサンプルを外した本番状態をコミットするには、このブランチ上で次を実行します。

```bash
python3 tools/build_column.py --production
```

そのあと `column/` と `sitemap.xml` をコミットします。一覧は「公開中の記事はまだありません。」になり、`column/sample-column/` は出力されません。`main` へ入れる前に、この状態を確認してください。公開はオーナーの確認後です。確認用のサンプル表示に戻すときは、`includeSamples` を `true` に戻して `python3 tools/build_column.py` を実行します。
