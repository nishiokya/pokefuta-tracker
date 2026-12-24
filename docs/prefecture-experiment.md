# 都道府県ページのデザイン比較

## 実施前に決めること

今回は日本語の県詳細のみ。2026年12月24日の公開分は動作確認用。12月25日から2027年1月21日までの28日間（日本時間）を比較し、1月22日0時以降の読み込みは現行版に戻す。一覧は対象外。

主指標は個別詳細リンクを押した人の割合。旧イベントの参考値16.4%から1.5ポイント改善を目標とし、両側5%・検出力80%の概算で各群10,000人以上を目安とする。地図ピンとGoogleマップの利用者率がそれぞれ1ポイント以上落ちた場合は採用を保留。Googleマップは新しい近隣候補の導線も含む。人数不足は判定保留。

| 設定 | 対象 | 実験名 | 主指標の分子 |
|---|---|---|---|
| off | なし。全ページで現行版を生成 | なし | なし |
| index | /prefectures/ | pref_index_v1 | pref_detail_click または pref_lid_click があるユーザー数 |
| detail | 設置済みの蓋がある県の日本語ページ | pref_detail_v1 | pref_lid_click があるユーザー数 |

各群の分母は同じ期間に同じ実験で `pref_exposure` があるユーザー数。分子はそのうち表示後に該当リンクをクリックした人を重複なく数える。県を経由せず写真から直接マンホールへ進む人も含む。リンク先の読み込み完了は測っていない。

1. GA4 でイベントスコープのカスタムディメンション `pref_experiment` と `pref_variant` を登録する。既存の `surface` はそのまま使う。
2. 現行の流入規模とクリック率をもとに、採用に値する最小の改善幅、必要人数、終了日、許容できる副指標の低下幅を事前に記録する。目安は曜日が一巡する週単位の比較。途中の優劣で終了日を動かさない。
3. 表示ユーザー数が A・B で大きく偏る、特定端末で計測が欠ける、両群に同じ利用者が多数入る場合は原因を調べ、判断を保留する。
4. GA4 の探索で実験名を絞り、表示から該当クリックへのファネルを a と b に分ける。一覧の二つのクリックは OR 条件にする。詳細では `prefecture_map_pin_click` と `prefecture_google_maps_click` も確認する。従来の `prefectures_index_click` にはカード内の別操作も含まれるので主指標には使わない。`pref_gallery_open` は B の展開操作の診断用。
5. 予定人数と期間を満たしたら両群の率の差と95%信頼区間を確認する。改善幅が事前基準を満たし、差の下限が0を上回り、副指標も許容範囲なら B を採用候補にする。不明確なら A を維持する。検索順位や検索流入は同じURLのため群別に判定できない。全体の異常を別途確認する。

## ローカル確認

リポジトリのルートから実行する。詳細を試すときは index を detail に変更する。

```sh
python3 -m apps.scraper.generate_prefecture_pages --experiment index --output dist/prefectures
python3 -m http.server 8080 --bind 127.0.0.1 --directory dist
```

画像や共通ヘッダーも確認する場合は通常の Pages ビルドと同様に dist に画像・共通アセットを用意し、ヘッダーを挿入する。

- [一覧 A](http://localhost:8080/prefectures/?pref_variant=a) と [一覧 B](http://localhost:8080/prefectures/?pref_variant=b)
- [東京 A](http://localhost:8080/prefectures/tokyo/?pref_variant=a) と [東京 B](http://localhost:8080/prefectures/tokyo/?pref_variant=b)

強制表示は localhost、127.0.0.1、[::1] だけ。割り当てを保存せず GA4 に送信しない。

## 配信と停止

`apps/scraper/generate_prefecture_pages.py` の `PREFECTURE_EXPERIMENT` を変更し、通常の Pages デプロイで反映する。詳細の期限は `DETAIL_EXPERIMENT_END` で指定する。停止は off に戻して再デプロイする。配信済みの古い HTML は更新されるまで残る。B の全面採用は別途テンプレートに反映する。

- 同じURLで現行版 a と写真版 b に等確率で割り当てる。ブラウザの localStorage には実験ごとに a または b のみ保存し、県を移動しても同じ案を使う。別端末、保存データの削除後は再抽選される。再実験時は JS の実験名の版番号を上げる。
- JavaScript 無効、保存不可、本文到着が割り当てから2秒を超える場合は現行表示で実験集計から除外する。低速環境の結果には一般化できない。通常のページ計測は従来どおり。
- `pref_exposure` は対象ページが可視になったときに1ページにつき1回送る。同じブラウザの再読込も発生するためイベント回数で率を計算しない。GA4 の通常の page_view は割り当ての分母には使わない。
