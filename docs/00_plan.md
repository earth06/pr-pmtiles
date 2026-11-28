# 気象データのタイルマップ配信デモ

このリポジトリでは降水分布や風のベクトル場のアニメーションをwebGIS上に表示するデモアプリを作成する。


## 技術基盤

### フロントエンド

webgis
* maplibre
* deckgl

### バックエンド

webアプリ
* fastapi

タイル配信
* pmtiles:降水分布
* zarr:風ベクトル


## ロードマップ


### STEP1 降水分布のタイル配信

1. 複数の時刻断面を含む降水分布データをTexture Atlas方式のpmtiles形式にするモジュールをlib/以下に整備する。
2. fastapiでpmtilesの配信部分を実装
3. フロントエンド側でmaplibre+deckglで国土地理院の地形図上に降水分布をレンダリングし、降水分布のコマ送り機能を実装する。

降水分布データは降水強度rrを下記の分類で量子化しデータ量を削減する。 
透過率は50%とする。これはフロントエンドでの調整でもよい。

```bash
rr=0: RGB(0,0,0):透明
0  <rr <1: RGB(242,242,242)
1  <=rr<5: RGB(160,210,255)
5  <=rr<10: RGB(33 ,140,255)
10 <=rr<20: RGB(0 ,65,255)
20 <=rr<30: RGB(250 ,245,0)
30 <=rr<50: RGB(255 ,153,0)
50 <=rr<80: RGB(255 ,40,0)
80 <=rr: RGB(180 ,0,104)
```


### STEP2 風のベクトル場の粒子アニメーション

TODO: STEP1の実装が完了次第詳細化する。

## テスト用データ

降水分布のテスト用データはdata/以下に配置済み
```bash
Z__C_RJTD_20160822020000_SRF_GPV_Ggis1km_Prr60lv_ANAL_grib2.bin: 現在時刻の降水分布 
Z__C_RJTD_20160822020000_SRF_GPV_Ggis1km_Prr60lv_FH01-06_grib2.bin: 現在時刻から1~6時間先までの降水分布

```

## 降水分布データのデコード最小サンプル

```python
sys.path.append("/home/takato/Git/pr-pmtiles/lib")
import jma_srfanal, jma_srf
anal = jma_srfanal.JMA_SRFANAL.read_file("../data/Z__C_RJTD_20160822020000_SRF_GPV_Ggis1km_Prr60lv_ANAL_grib2.bin")
fcst = jma_srf.JMA_SRF.read_file("../data/Z__C_RJTD_20160822020000_SRF_GPV_Ggis1km_Prr60lv_FH01-06_grib2.bin")
ds_anal = anal.to_xarray()
ds_fcst =  fcst.to_xarray()
```




