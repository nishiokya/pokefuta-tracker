# 楽天・KKday の掲載と点検

`dataset/affiliate_links.json` の defaults を言語・ページ種別で選び、pages の一致するキーで上書きする。ページ生成時に決まり、同じページでは全員が同じ内容を見る。比較は掲載期間を分ける。日本語の県ページは地図の比較中（2027年2月1日 0時 JST まで）は baseline のままにし、終了後に変更を判断する。

## pages の例

```json
{
  "ja/trip/kyoto": {
    "experiment": "kyoto-01",
    "variant": "walk",
    "links": ["hotel", "experience"],
    "lead": "京都の宿と梅小路での寄り道を探す",
    "labels": {"rakuten_hotel": "京都市内に泊まる"}
  },
  "zh-TW/prefectures/hokkaido": {
    "experiment": "hokkaido-01",
    "variant": "car",
    "query": "北海道 租車",
    "lead": "自駕尋找寶可夢人孔蓋，先比較北海道的租車方案。",
    "label": "在KKday查看北海道租車"
  },
  "zh-TW/manholes/1": {"enabled": false}
}
```

- 日本語の旅と市区町村（例 `ja/municipalities/kyoto/kyoto`）では hotel と car は配列順。experience はその下のテキストリンク。地点IDが experiences にある場合のみ最大1件。島の体験は県に出さない。広告枠の非表示は enabled を false にする。
- 楽天ブックスは `dataset/pokemon_plush_links.json` にある対象だけ。例として `ja/pokemon/pikachu` の query で検索語を変更できる。
- KKday は英語・繁体字のトップ（en/top、zh-TW/top）、県、詳細で独立。県と詳細の共通検索語は英語が kkday_queries_en、繁体字が kkday_queries。個別の query を優先する。検索結果の品揃えは目視確認する。
- 既存の地図吹き出しと旅の一覧の固定リンクは対象外。

## 楽天の地区とレンタカーの例外

楽天の宿泊地区と市町村の境界が異なるため、次の地域は目的地に合わせて設定している。

- 小千谷は小千谷を含む地区がないため、隣の長岡の地区（`niigata/kita`）を使う。
- 斑鳩は法隆寺周辺の宿がある `nara/hokubu` を使う。
- 香取は佐原の宿がある `chiba/choshi` を使う。
- 小笠原は船で渡るため、旅と市区町村の両ページで本土のレンタカーを表示しない。

## 計測

2026年11月24日から計測している旅・市区町村の楽天リンクは、[#1117](https://github.com/nishiokya/pokefuta-tracker/pull/1117) のマージ後に観光体験が本番に出た日（JST）を境に集計を分ける。切り替え当日は除外し、同じページの宿（`destination=rakuten_hotel`）とレンタカー（`destination=rakuten_rental_car`）をそれぞれ前後ともページビューを分母に比較する。`affiliate_impression` を分母にした比較は導入後の期間に限る。

GA4 でイベントスコープの affiliate_experiment、affiliate_variant、surface、destination、page_lang を登録する。画面に半分以上表示されたリンクの affiliate_impression は各ページ表示でリンクごとに1回。従来の *_affiliate_click を同じ条件で集計し、表示数で割る。広告を非表示にした期間はページビューを分母にする。入口別の直帰率も比較する。baseline は計測追加なし。クリックと成果確定は別々に扱う。

## k11

ユーザータイマー pokefuta-affiliate.timer が毎日 09:15 JST に起動。実行場所は ~/.local/share/pokefuta-affiliate。GitHub の main から設定だけを読み取る。初回マージ前は seed.json を使い、main から読み込めた後は古い設定を使わない。スクリプトと systemd の更新時はこのディレクトリの review.py と ~/.config/systemd/user/ の同名ユニットを更新して systemctl --user daemon-reload を実行する。

楽天の体験は毎日、他の候補は曜日別に週1回。広告経由のアクセスを発生させない。reports/YYYY-MM-DD.json の reachable はページ応答の確認のみ。空席や商品数を保証しない。楽天の体験が2日連続で同じホスト・商品パスでの404・410または明示的な販売停止の場合に限り、reports/affiliate_links.proposed.json に無効化案を出す。ブロックや通信障害は除外する。提案は当日分で上書き。main との差分を確認し必要な変更だけをレビューする。自動公開・自動PR・GA4認証情報の転送は行わない。

### KKday の目視確認

k11 からの KKday へのアクセスは HTTP 403 で拒否されることがある。`http-403` と `skipped-blocked` は未確認を表す。自動点検だけではリンク切れや検索結果が0件の状態を判別できないため、月1回と検索語の変更時に英語・繁体字の両方をブラウザで確認する。広告計測用の `cid` を付けずに検索結果を開き、言語・地域が合っていることと、予約できる商品があることを確認する。

```sh
ssh k11 'systemctl --user list-timers pokefuta-affiliate.timer'
ssh k11 'journalctl --user -u pokefuta-affiliate.service -n 10'
scp k11:.local/share/pokefuta-affiliate/reports/affiliate_links.proposed.json /tmp/affiliate_links.proposed.json
diff -u dataset/affiliate_links.json /tmp/affiliate_links.proposed.json
```
