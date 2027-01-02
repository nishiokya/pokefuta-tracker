# マンホール詳細ページ 共通仕様

data.pokefuta.com（tracker）と pokefuta.com のマンホール詳細ページを共通化するための仕様。

## 方針

- **未ログイン時の構成は tracker 側（現行の `generate_manhole_pages.py` の出力）に寄せる。**
  未ログイン訪問者の意図（場所を調べる・行く・周辺を回遊する）に合い、SEO資産もこちらにあるため。
- pokefuta.com の強みである「みんなの写真」ギャラリーと投稿CTAは共通仕様に取り込む（tracker へ逆輸入）。
- ログイン時の体験（写真図鑑・訪問記録・コメント投稿）は pokefuta.com 専用レイヤーとして共通構成の上に重ねる。tracker はログインレイヤーを持たない。

## 共通セクション構成（上から順）

表の行の並びが上からの順。番号は見出しの識別用で、並びとは一致しない（2026-11-28 に、現地の案内を写真の一覧より先に読ませるため 5・5b を 3 の前へ移した。広告は 5b と 3 の間。写真館の蓋ページもコメント欄が写真一覧の前）。4 のアクションはヒーローの中に出る。

| # | セクション | 内容 | 未ログイン | pokefuta.com ログイン時 |
|---|---|---|---|---|
| 1 | 戻る導線 | 全国マップ／一覧へ戻る | 共通 | 共通 |
| 2 | ヒーロー | 代表写真＋撮影者クレジット、タイトル(h1)、バッジ（レア・初期等）、タグ、統計チップ（県内枚数・30km圏内件数） | 共通 | 「あなたの写真」があればそちらを優先表示＋写真図鑑ステータス |
| 4 | アクション | 「写真を投稿」（→ pokefuta.com、未ログインはログインCTA文言）／「Google Mapsで行き方を見る」 | 共通 | 投稿フォームへ直行 |
| 5 | 設置場所 | 都道府県・市区町村・施設・住所・**口コミから**（旅情報チップ） | 共通 | 共通 |
| 5b | 訪れた人のひとこと | 公開訪問のひとことを原文で新しい順に5件（投稿者・日付・写真）＋ひとことの投稿の呼びかけ | 共通（tracker 実装済み） | pokefuta.com は既存の「訪れた人のひとこと」 |
| 3a | 風景・ぬいぐるみ・雪の写真 | 分類ごとに最大4枚（`docs/api/tagged-photos.json` の `by_manhole`）。写真1枚は1つの分類だけ（雪 → ぬいぐるみ → 風景の順に取る）。風景は蓋が小さく下のほうに写る写真（場所が分かることが多い）を先、人の写る写真を最後にする（`landscape_rank`）。写真の無い分類は出さず、ここに出した写真は 3 から外す。看板は判定の精度を測ってから決める（2027-01-02） | 共通（日本語ページのみ） | 未定 |
| 3 | みんなの写真 | 公開写真ギャラリー（代表含め最大13枚。2026-11-05 に5枚から増やした）。全量は pokefuta.com へのリンクで誘導（出しきれない蓋は「写真館で全 N 枚を見る」） | 共通（**新設**） | 自分の写真バッジ付き、「別の構図を追加する」CTA |
| 6 | 近くのデザインマンホール | 20km以内のガンダム蓋・キャラクターマンホール・写真館投稿（最大5件・距離付き）。写真館に投稿がある蓋は `pokefuta.com/design-manholes/{id}` へ直リンク＋写真、無い蓋は一覧へフォールバック＋「📷 写真募集中」 | 共通（tracker実装済み） | pokefuta.com は今後 |
| 7 | 次に寄れるポケふた | この蓋を撮った人が同じ日に次に撮りに行った蓋を多い順に最大5件（直線距離・次の撮影までの時間つき、30km の上限なし。`dataset/visit_durations.json` の `next`）。記録が無い蓋は30km以内を直線距離の近い順に5件で、説明文で区別する。ポケふた旅のエリアの蓋はエリアの回り方。設計は [next-manhole-from-records.md](next-manhole-from-records.md) | 共通 | 共通 |
| 8 | 登場ポケモン | 4言語名・タイプ・世代・「同じポケふたを見る」（検索向け情報のため旅情報の下に配置） | 共通 | 共通 |
| 9 | 同じポケモンのポケふた | 全国の同ポケモン設置 | 共通 | 共通 |
| 10 | 県内のポケふた | 同県リスト | 共通 | 共通 |
| 11 | リンク・共有 | X/LINE/Web Share、公式サイト、県マップ、全国マップ | 共通 | 共通 |
| 12 | コメント | 閲覧＋投稿 | pokefuta.com のみ（閲覧可、投稿はログイン） | pokefuta.com のみ |

- セクション6のデータソース: `docs/gmanhole.ndjson` / `dataset/aichi_character_manholes.ndjson`（active＋installed＋公式系座標のみ）/ `docs/design_manholes.ndjson`（写真館投稿。canonical_ref / nearby_refs でマスタ蓋に合流し、写真館詳細リンクと写真として使う。ポケふた至近の投稿は除外）。🎨近接称号バッジは本文の `#design-manholes` アンカーにリンクする。

- tracker は 1–11 を静的HTMLに焼き込む（現行どおり日次）。
- pokefuta.com は同じ順序・同じ見出しで描画し、12 とログインレイヤーを追加する。

## 口コミ（セクション5・5b）

- データ: import-manhole-photos.yml の `--reviews-output build/manhole-reviews.json`。**リポジトリにはコミットせず** artifact「manhole-reviews」（保存2日）で pages-deploy.yml に渡す（非公開に戻したひとことを公開の Git 履歴に残さないため。PR #929 の Codex レビュー）。artifact が取れない日は口コミの欄なしで出る。公開訪問（`visit.is_public`）のひとことを訪問ごとに1件、原文のまま。`visit` から直接読むので、風景の写真だけの訪問のひとことも入る（写真の読み込みは風景を外している）。利用者の情報は表示名と `public_user_id` まで
- 出さないもの（`apps/scraper/manhole_reviews.py`）: 数字だけ（自分の訪問の通し番号）、同じ人が同じ文を3つ以上の蓋に書いた定型文のうち旅情報を含まないもの。同じ蓋に同じ文が並ぶときは1件にまとめ「ほかN人も同じひとこと」
- 旅情報チップ: 決まった言い回しの一致だけで作る（LLM で要約しない）。言い回しは写真館の投稿フォームの候補（pokefuta `src/lib/visit-tip.ts` の `VISIT_TIP_SUGGESTIONS`）に揃える。「道の駅から車で10分」のように別の場所として出る道の駅や、「配布終了」のカードは数えない。チップには根拠の件数と最新の年月を必ず添える。駐車場の「あり／なし」が食い違うときは新しい言及の側。「〜わけではない」などの打ち消しは数えない
- 呼びかけ: 口コミが0件の蓋にも出す。駐車場のチップが無い蓋は「駐車場の情報がまだありません」と名指しする。投稿（`/upload?manhole_id=`）と、投稿済みの写真にひとことを足す（写真館の蓋ページ）の2つ。GA4 は `click_review_cta`（`cta`: upload / add_to_posted、`missing`）と `click_reviews_more`、surface は `manhole_reviews`
- 口コミのデータがあるとき、代表写真のひとことはヒーローに重ねない（5b にまとめる）。ファイルが無い実行では今までどおりヒーローに出し、5b は出さない
- 写真館向け: 同じチップを `docs/api/manholes.json` の各蓋に `review_tips`（`{tips: [{key, label, count, latest}], review_count, missing}`）として載せる（`export_app_snapshot.py`）。写真館は言い回しの判定を作り直さずこれを読む。集計値だけで表示名・本文は載せない。口コミが読めない回は `review_tips` 自体を付けない
- 設置前の蓋には 5b を出さない。訳したページ（/en/ など）には出さない（原文が日本語のため）

## データソース対応表

| セクション | tracker 側ソース | pokefuta.com 側ソース |
|---|---|---|
| ヒーロー・ギャラリー | `docs/latest-manhole-photos.json`（拡張版）＋ `dataset/manhole/image/` | `/api/manholes/[id]`（公開写真） |
| タイトル・バッジ・タグ・設置場所 | `docs/pokefuta.ndjson` ＋ `manhole_titles.json` | `docs/api/manholes.json`（import-manhole-photos.yml 焼き込み） |
| 登場ポケモン | `docs/pokemon_metadata.json` | 同スナップショット or 既存API |
| 近隣・同ポケモン・県内 | `docs/pokefuta.ndjson`（生成時に計算） | 同スナップショットから計算 |

## 複数写真の扱い

現行の `latest-manhole-photos.json` は 1マンホール=最新1枚。以下のとおり拡張する。

### エクスポート拡張（tracker repo: `apps/scraper/export_latest_manhole_photos.py`）

- `photos[manhole_id]` の既存フィールドは**そのまま維持**（後方互換）。代表写真は `dataset/manhole_featured_photos.json` の手動指定を優先し、指定がない・削除済み・非公開の場合は**スコア順で先頭**の公開写真へフォールバックする（2026-10-04 から。それまでは最新）。フォールバックでは**撮影位置（`visit.shot_location`）のある写真だけ**から選び、位置のある公開写真が1枚も無い蓋だけスコア順の先頭にする（2026-12-23 から。位置なしの投稿は距離で確かめていないので、326 に入った 325 の写真が 326 の代表になっていた）。
- 各エントリに `representative_source`（`curated` / `score`）と `gallery` 配列を追加。ギャラリーは代表を先頭に置き、残りを**スコア順**で**最大13枚**（`DEFAULT_GALLERY_LIMIT`。公開写真は1蓋あたり中央値11枚、2026-11-05）。あわせて `public_photo_count`（公開・風景でない写真の本当の枚数。ギャラリーの上限で切らない）を書く。
- **スコア順**（`rank_photos` / `photo_rank_key`）: 採点済みの候補 → 未採点 → 採点で候補外、の段。採点済みの候補の中では蓋が真ん中で正方形に収まる写真（`ai_tags.scene = centered_clean` かつ `ai_tags.lid_fits`）を先、次に `photo.quality_score` の高い順、最後に新しい順。スコアと AI タグは k11 の manhole-score が毎朝 05:15 に書く（このジョブは 05:30）。蓋の採点済みの候補すべてに `ai_tags.rep_score`（代表くらべから学習した代表写真の点。quality_score/0.10.0 から）があるときは、「正方形に収まる（`lid_fits`）→ `rep_score` の高い順」で並べる（`rank_photos`）
- 代表・`gallery` の各エントリに `crop`（`ai_tags.crop`。正方形の位置 [x0, y0, x1, y1]、0〜1、無ければ null）。取り込みがこの位置で切る

```jsonc
"photos": {
  "1": {
    "manhole_id": 1,
    "photo_id": "...",        // 代表（手動選定、なければ撮影位置のある写真のスコア順の先頭）
    "representative_source": "curated",
    "url": "...",
    "display_name": "...",     // 代表写真の撮影者名
    "public_user_id": "...",   // 代表写真の投稿者の公開UUID（gallery 各エントリにも同名キーあり）
    "...": "...",
    "gallery": [
      { "photo_id": "...", "url": "...", "storage_key": "...", "shot_at": "...", "created_at": "...", "display_name": "...", "public_user_id": "..." }
    ]
  }
}
```

- 対象は `is_public = true` の写真のみ。撮影者名のキーは既存の代表写真と同じ `display_name`（app_user の display_name を引く）。
- 手動指定写真が非公開・削除済み・別マンホールの写真なら採用せず、自動的にスコア順の先頭の公開写真へ戻す。日次同期を失敗させない。
- 代表・`gallery` の各エントリに `public_user_id`（app_user.id の公開UUID）を含める。投稿者の公開スタンプ帳 `pokefuta.com/users/{public_user_id}/visits` へのリンク生成に使う。

### 取り込み拡張（tracker repo: `apps/tools/import_latest_manhole_photos.py`）

- 代表: 現行どおり `dataset/manhole/image/{id}_latest.jpeg`。
- 代表のタイル用: `dataset/manhole/image/{id}_lid.jpeg`（360px）。エントリの `lid`（`ai_tags.lid`、蓋の枠）に合わせて拡大し、正方形を蓋でいっぱいにする（蓋の長い辺 × 1.04、最大 3 倍、はみ出しは地の色）。蓋の枠が無ければ作らず、古いものは消す。都道府県ページ・タグページの小さいタイルはこれを使い、無ければ `_latest`（`apps/scraper/manhole_tile_image.py`）
- ギャラリー: `dataset/manhole/image/{id}_{photo_idの先頭8桁(hex)}.webp`（360px 正方形、WebP 品質78、1枚40KB前後。2026-11-05 までは 720px の `.jpeg` で、残っているものは取り直さずに作り直して消す）。代表と重複する photo_id はスキップ。既存ファイルは再ダウンロードしない（冪等）。切り抜きの決め方を変えたときは、手動実行で `refresh_gallery` を選ぶと既存のギャラリー画像も切り直す。
- **リポジトリ肥大対策**: ギャラリーはサムネイルでしか出さない（拡大表示なし）ので 360px の WebP で保存（720px JPEG の 1/4）。正方形はエントリの `crop` があればその位置（蓋の枠に寄せた位置）、無ければ真ん中。エクスポートから外れた photo_id のファイルは自動削除（`--limit` 指定時は削除しない）。

### ページ生成（tracker repo: `generate_manhole_pages.py`）

- `gallery` が2枚以上のときのみセクション3を描画。代表をヒーロー、残りをサムネイルグリッド。
- 末尾に「すべての写真を見る → pokefuta.com/manhole/{id}」リンク。
- `gallery` 未定義・1枚以下は現行と同じ見た目（後方互換）。
- 撮影者クレジット（ヒーロー・ギャラリー共通）: `public_user_id` が有効なUUIDのとき `📷 表示名` を `pokefuta.com/users/{public_user_id}/visits` へのリンク（`.poster-link`）にする。無効・欠落時は従来どおりテキスト表示。
- セクション10（リンク）に「ポケふた写真館」カードを常設し `pokefuta.com/manhole/{id}` へ飛ばす（ギャラリー非表示のふたにも写真館導線を確保）。

## 実装ステップ

1. **tracker repo**: `apps/scraper/export_latest_manhole_photos.py` に `gallery` 追加（後方互換。2026-07-19 に pokefuta repo から移管済み）
2. **tracker repo**: `apps/tools/import_latest_manhole_photos.py` のギャラリーDL＋縮小＋掃除
3. **tracker repo**: `generate_manhole_pages.py` にギャラリーセクション追加
4. **pokefuta repo**: `ManholePage.tsx` の未ログイン時レイアウトを本仕様のセクション順に再構成（近隣・同ポケモン・県内セクションの新設を含む）
5. `.claude/commands/import-photos.md` の手順・確認事項を更新

1〜3 と 4 は独立して進められる。1→2→3 の順でデータから先に通す。
