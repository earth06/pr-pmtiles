# 降水分布と地上風マップ

国土地理院の標準地図に、気象庁の解析雨量・降水短時間予報とMSMの地上10 m風を重ねて表示するローカルデモです。同梱データでは2016年8月22日11〜17時（日本時間）の7時刻を選べます。時刻を固定すると、その時刻の風向・風速に沿って粒子が流れます。「地上10 m風」で表示を切り替えられます。

## 起動

リポジトリのルートで実行します。

```bash
uv run python -m lib.precipitation
uv run python -m lib.wind
uv run uvicorn app.main:app
```

ブラウザで [http://127.0.0.1:8000](http://127.0.0.1:8000) を開きます。先頭2行は初回またはデータ変更時に実行します。背景地図と表示ライブラリの読み込みにはインターネット接続、風の表示にはWebGL 2とgzip展開（DecompressionStream）に対応したブラウザが必要です。

## 降水タイル

`lib/precipitation.py` は同じ基準時刻・格子の解析用GRIB2と1〜6時間予報用GRIB2を読み、`data/rain.pmtiles` を生成します。別の入力には `--analysis` と `--forecast`、別の生成先には `--output` を指定できます。

- 256ピクセルのXYZタイルをズーム0〜7で生成します。北緯35度のズーム7は約1.00 km/ピクセルで、元データの1 kmメッシュに相当します。格子の値は最近傍で取得し、ズーム8以上ではズーム7の降水タイルを拡大します。
- タイルごとに7時刻を横一列に並べた1792 × 256ピクセルのパレットPNGを格納します。降水は8階級・不透明度50%、無降水と欠測は透明、80 mm/h以上は紫です。
- FastAPIがHTTP Rangeに対応してアーカイブを配信します。ブラウザは表示範囲のタイルを読み込み、選択時刻に応じてdeck.glが参照する画像座標を切り替えます。

## 風データと粒子

`lib/wind.py` は `data/msm_surf_201608220000Z.nc` の全16時刻をZarr v3に変換します。入力変数 `u2m`・`v2m` は同梱GRIB2の地上10 m風に対応します。別の入力・出力には `--input`・`--output` を指定できます。

- 1時刻の東西・南北風を0.01 m/s刻みの符号付き16ビット整数で1チャンクに格納します。有効時刻はUTCで照合します。11時の降水にはMSMの2時間予報、17時の降水には8時間予報が対応します。
- ブラウザは `/wind.zarr/zarr.json` と選択時刻のチャンクを取得します。連続再生中は次の1時刻を先読みします。変換済みストアの実体は `data/.wind.zarr-versions/` にあり、`data/wind.zarr` が最新世代を指します。同じ入力で再生成した場合は同じ世代を再利用します。
- WebGL 2のTransform Feedbackで粒子を更新し、短い軌跡を降水の上に描きます。表示速度はズームに合わせて調整し、同じ表示範囲内では風速に比例します。風をオフにしたときと非表示タブでは粒子の更新が止まります。

背景地図の出典は[国土地理院（標準地図）](https://maps.gsi.go.jp/development/ichiran.html#std)です。

## 降水ナウキャスト（5分）のデコード

`JMA_NOWC` は1 km格子の `Prr05lv_FH0005-0100` を読み込みます。`rr(time, lat, lon)` は5〜60分先の12時刻の降水強度（mm/h）です。`time` は各5分区間の終了時刻（UTC）、欠測は `NaN`、無降水はゼロです。[気象庁の5分版フォーマット](https://www.data.jma.go.jp/suishin/shiyou/pdf/no11801)

```python
from lib.jma_nowc import JMA_NOWC

forecast = JMA_NOWC.read_file(
    "data/Z__C_RJTD_20210817090000_NOWC_GPV_Ggis1km_Prr05lv_FH0005-0100_grib2.bin"
)
ds = forecast.to_xarray()
```
