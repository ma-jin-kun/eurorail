#!/usr/bin/env bash
# OpenStreetMap の国ごとのデータ（Geofabrik）から、線路と駅だけを取り出して1つにまとめる。
# 出力: $OUT/rail.geojsonseq（GitHub Actions のキャッシュに入れて使い回す）
set -euo pipefail
WORK=${WORK:-/mnt/osm}
OUT=${OUT:-osm}
mkdir -p "$WORK" "$OUT"
COUNTRIES="united-kingdom france belgium netherlands luxembourg germany switzerland austria italy spain portugal
denmark sweden norway finland poland czech-republic slovakia hungary serbia greece estonia latvia lithuania"
for c in $COUNTRIES; do
  echo "== $c"
  ok=0
  for url in "https://download.geofabrik.de/europe/$c-latest.osm.pbf" \
             "https://download.openstreetmap.fr/extracts/europe/${c//-/_}-latest.osm.pbf"; do
    if curl -sSfL --retry 4 --retry-all-errors --retry-delay 15 --connect-timeout 30 \
         -A "eurorail-geometry/1.0 (https://github.com/ma-jin-kun/eurorail)" -o "$WORK/$c.osm.pbf" "$url"; then
      ok=1; echo "取得: $url"; break
    fi
    echo "失敗: $url"
  done
  [ "$ok" = 1 ] || { echo "$c を取得できませんでした"; exit 1; }
  ls -lh "$WORK/$c.osm.pbf"
  osmium tags-filter "$WORK/$c.osm.pbf" w/railway=rail,construction,proposed n/railway=station,halt \
    -o "$WORK/rail-$c.osm.pbf" --overwrite
  rm -f "$WORK/$c.osm.pbf"
done
osmium merge "$WORK"/rail-*.osm.pbf -o "$WORK/rail.osm.pbf" --overwrite
osmium export "$WORK/rail.osm.pbf" -f geojsonseq --geometry-types=linestring,point -a id \
  -o "$OUT/rail.geojsonseq" --overwrite
ls -lh "$OUT/rail.geojsonseq"
