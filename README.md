# ヨーロッパ高速鉄道

ヨーロッパの高速鉄道網を、地図と列車図鑑で学ぶアプリです。ヨーロッパ学習教材シリーズの第4弾です。

公開ページ：https://ma-jin-kun.github.io/eurorail/

## 2つのモード

- **旅のガイド**：はじめてヨーロッパの列車に乗る人向け。主な区間の所要時間、予約の受付開始、駅や車内で目にすることば。
- **鉄研**：鉄道が好きな高校生向け。開業年のスライダー（1976〜2040年）、建設中・計画中の線、車両のしくみや電化方式。

## いまあるもの（試作）

- 地図：高速線98本、駅114、主な区間48。白地図と、OpenRailwayMapの「くわしい鉄道地図」（凡例つき）
- 列車図鑑：31形式（写真つき）と、最高営業速度くらべ
- 用語集：駅と列車のことば（5か国語）、列車の種類（国別）、鉄研の用語

データは2026年12月7日時点です。所要時間の多くは目安で、公式の時刻表でまだ確かめていません。

## ファイル

- `index.html`：アプリ本体
- `data/rail.js`：駅、線、区間、列車、用語のデータ
- `data/map.js`：白地図
- `data/photos.js`：列車の写真の一覧（撮影者、ライセンス、Wikimedia Commonsのページ）
- `photos/`：写真のコピー。GitHub Actions（`.github/workflows/photos.yml` と `tools/fetch_photos.py`）が `data/photos.js` をもとに Wikimedia Commons から取り込みます
- `flags/`：国旗
- `vendor/`：Leaflet 1.9.4

## 出典とクレジット

- 白地図：Natural Earth（world-atlas）
- 国旗：[flag-icons](https://github.com/lipis/flag-icons)（MIT）
- 駅の位置：[Trainline の駅データ](https://github.com/trainline-eu/stations)（ODbL）
- 地図の線：OpenStreetMap の線路の位置から作りました（地図データ © OpenStreetMap の貢献者、ODbL）。`data/geo_in.json` のおおよその経由地点をもとに、GitHub Actions（`.github/workflows/geometry.yml` と `tools/route_lines.py`）が Geofabrik の国別データから線路をたどり、`data/geo_out.json` に書きます
- 予約の受付開始：[The Man in Seat 61「European train booking horizons」](https://www.seat61.com/european-train-booking-horizons.htm)
- くわしい鉄道地図：地図データ © [OpenStreetMap](https://www.openstreetmap.org/copyright) の貢献者、鉄道の表示 [OpenRailwayMap](https://www.openrailwaymap.org/)（CC-BY-SA 2.0）、表示のしくみ [Leaflet](https://leafletjs.com/)（BSD-2-Clause）
- 列車の写真：Wikimedia Commons。撮影者とライセンス（CC BY、CC BY-SA、CC0）は `data/photos.js` と、アプリの「出典」ページにあります
- 凡例の色：[OpenRailwayMap-CartoCSS](https://github.com/OpenRailwayMap/OpenRailwayMap-CartoCSS) の地図の作り方に合わせました
- 高速線と列車の情報：Wikipedia（日本語版・英語版・ドイツ語版）の各記事と報道
