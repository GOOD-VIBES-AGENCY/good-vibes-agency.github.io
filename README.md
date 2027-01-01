# GOOD VIBES AGENCY サイト

このリポジトリは https://goodvibesagency.tokyo/ の配信元です。GitHub Pages が `main` のルートをそのまま公開します。

`/gva-ugc-lp/` や `/gva-kuchikomi-lp/` は別リポジトリの Pages で、このリポジトリのファイルではありません。

## コラム記事の追加

1. `content/column/posts/<slug>/` を作る。`<slug>` は半角英小文字・数字・ハイフン。
2. 同じフォルダに `index.md` と画像を置く。先頭は次の形式。

```md
---
title: 記事タイトル
date: 2027-01-01
updated: 2027-01-01
description: 一覧と検索結果に出す概要
thumbnail: thumb.png
sample: false
draft: false
---

本文。画像は `![説明](figure.png)` と書く。
```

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

または `content/column/config.json` の `includeSamples` を `false` にしてからビルドします。`main` へ入れる前に、この状態で一覧が空になることを確認してください。公開はオーナーの確認後です。
