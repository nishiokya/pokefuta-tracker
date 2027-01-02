manhole_titles.jsonは手動で更新している
dataset/prefecture_events.json は手動更新（都道府県ページに出す開催中スタンプラリー等のリンク。end_date 過ぎは日次再生成で自動非表示）
dataset/features/<slug>.json は手動更新（特集。1本1ファイルで /features/<slug>/ ができる。highlight_until まではトップと /summary/ にも出る。書式は apps/scraper/features.py。本文とニュース（<section id="news">）は <slug>.html に HTML でも書け、許可タグ以外があると特集ごと出ない。書き方・作業の流れは dataset/features/README.md。PR では check-features.yml が検査する）
dataset/pokemon_plush_links.json は手動更新（ポケモンのページ（日本語）に「ぬいぐるみを楽天ブックスで探す」（広告・楽天アフィリエイト）を出すポケモンと検索語。GA4 でアクセスの多いポケモンのページを選び、楽天ブックスにそのポケモンのぬいぐるみがあることを確かめてから足す。2026-11-28 に上位20匹で始めた。様子を見て、商品の一覧を出す（楽天の商品検索 API）かを決める）
dataset/pokemon_park.tsv は手動更新（ポケモン公園。開園したら1行足し、manhole_id に園内のポケふたの番号を書く（公園との対応は距離で推さない）。status が open で manhole_id がある公園は、マンホール詳細ページに「ポケモン公園の中」の札と欄が出る。同じ蓋を特集 dataset/features/pokemon-parks.json の manholes にも足す（test_pokemon_parks が両方の食い違いを検査）。出典 official_url はポケモン公式か自治体のページ。2026-12-20 時点で6県13か所）
dataset/pokemon_representatives.json は手動更新（ポケモンごとの代表のマンホール。manhole-ai の Tools/pokemon-rep で選び、export_reps.py の出力を入れる。トップの「人気のポケモンから探す」、/pokemon/ のカード、ポケモンのページの上の1枚と og:image のように1枚だけ出す所で使い、ポケモンのページの一覧は全部出す）
dataset/prefecture_oshi_pokemon.json は手動更新（公式の推しポケモン。/prefectures/ の「47都道府県のご当地ポケモン一覧」に出す。ポケモンローカルActs（https://local.pokemon.jp/municipality/）の県のページで確かめたものだけ、source_url と verified_at を付けて足す。2026-12-04 時点で12道県）
dataset/trip_areas.json は手動更新（/trip/ のエリア。マンホールIDの組を登録すると、日次の Pages デプロイでページができる。地点が欠けた・設置予定のエリアは出ない）
dataset/pokefuta_coord_overrides.json は手動更新（公式の緯度経度が実際の設置場所とずれているポケふたの上書き。update-pokefuta.yml が docs/pokefuta.ndjson を書くときに apps/scraper/coord_overrides.py で当てる。公式の生データ apps/scraper/pokefuta.ndjson は変えない。公式側の座標が変わったら上書きをやめて警告。写真館（pokefuta.com）の manhole.location は別にマイグレーションで直す）
dataset/visit_durations.json は手動更新（k11 の DB バックアップで `apps/tools/build_visit_durations.py` を実行して PR。集計値だけで人数は載せない。公開の記録で1日で全部回った人が3人以上の組だけ（時間の幅は非公開も含める。`MIN_PUBLIC_PEOPLE`）。県・市・trip のページの所要時間はこれを読む）
dataset/provisional_manholes.json は手動更新（公式サイトに載っていない新しいポケふたの仮番号 9001〜。写真館のデザインふた投稿が来たものだけ1行足し、同じ投稿を dataset/design_manhole_overrides.json に canonical_ref "pokefuta:<仮番号>" で書く。緯度経度・写真は投稿から取る。docs/pokefuta.ndjson には入れず、Pages のデプロイで `apps/scraper/provisional_manholes.py` が公式＋仮を build/ に書き出し、詳細・県・ポケモンのページと sitemap が読む。地図（map.html）とトップの新作欄は仮番号だけの dist/provisional_manholes.ndjson を重ねる。全国の枚数・まとめ・トリビア・スタンプ帳は公式のみ。公式に載ったら official_id に正式な番号を書く）
dataset/provisional_wanted.json は手動更新（設置が発表されたが写真館に投稿が来ていない＝緯度経度が分からないポケふた。群馬・高知の県ページとトップに「緯度経度を調べています」カードを出す。図鑑に同じ自治体の蓋が入るとその場所は自動で消える）
pokefuta.ndjsonはapps/scraperで更新している
latest-manhole-photos.json と docs/api/*.json は import-manhole-photos.yml が Supabase から日次一括生成（画像DL込み。pokefuta.com アプリの /api/manholes・/api/site-stats は docs/api を読む。手動で回すときだけ `/import-photos` スキル）
訪れた人のひとこと（公開訪問の visit.comment を原文で。詳細ページの「口コミから」チップと「訪れた人のひとこと」の元）も同じジョブが読むが、**リポジトリにはコミットしない**（非公開に戻したひとことが公開の Git 履歴に残り続けるため）。artifact「manhole-reviews」（2日で消える）に上げ、pages-deploy.yml が build/ に引く。pages-deploy.yml は日次ジョブの一番新しい main の実行の artifact だけを使い、取れない日（口コミの取得失敗を含む）は古い実行に戻らず口コミの欄なしで出る。数字だけ・定型文の除外とチップの言い回しは `apps/scraper/manhole_reviews.py`。非公開に戻したひとことは次のデプロイまで残る
みんなのマンホール写真ギャラリー（/gallery/・/gallery/plush/・/gallery/snow/・/gallery/night/・/gallery/feet/・/gallery/landscape/）は、日次ジョブが同じ写真の読み込みから書く docs/api/tagged-photos.json を Pages のデプロイで `generate_gallery_pages.py` が静的ページにする（plush・snow は写真館の /photos/plush・/photos/snow を移したもの、night・feet・landscape は図鑑だけ。画像は写真館の /api/photo/{id}、非公開に戻した写真の行は次の日次まで残る＝最大1日で了承済み）。写真カードのひとことは tagged-photos.json に入れず、口コミと同じ artifact「manhole-reviews」の `photo_comments`（写真 id → ひとこと）から付ける（2026-12-20。取れない日はひとことなし）。同じファイルの `by_manhole` は蓋の詳細の「風景・ぬいぐるみ・雪の写真」の段が読む（蓋ごと・分類ごとに新しい4枚まで、代表写真は除く。風景だけは場所の分かる写真が先で、/trip/ の地点の写真もこの先頭を使う。全国300枚の上限とは別。2027-01-02）

## 公開リポジトリとして守ること

このリポジトリと data.pokefuta.com は公開。2026-10-11 の点検では、全履歴・PR・Issue に秘密は出ていなかった。この状態を保つ。

- **資格情報は GitHub Actions の secrets にだけ置く**（`SUPABASE_SERVICE_ROLE_KEY`・`R2_*` など）。ワークフローでは `env:` で渡し、`echo`・`set -x`・`curl -v` でログに出さない。`pull_request_target` は使わない
- 称号（`docs/api/regulars.json`）は公開で訪問した枚数の5段階で、線は公開している（写真館の /badges）。2026-10-24 までの「週の数」の線（旧 secret `REGULAR_BADGE_RULE`）は使っていないが、数字は今後も書かない
- **PR・コミット・データに他ユーザーの名前・行動・auth UID を書かない。** 指すときは公開ID（`photo_id`・`public_user_id`・マンホールID）
- **公開する JSON（`docs/api/*.json`・`docs/latest-manhole-photos.json`）に出してよい利用者の情報は `public_user_id` と表示名まで。** auth の user_id・メール・署名付きURL・写真の位置情報（EXIF）は出さない
- Supabase の anon キー（`apps/web/assets/pokefuta-auth.js`）は公開前提の値。守りは写真館側の RLS とテーブル権限で効かせる

## ディレクトリ構成

- `apps/scraper/` — GitHub Actions から自動実行されるスクリプト群（update-pokefuta.yml / pages-deploy.yml / import-manhole-photos.yml）
  - `address_parser.py` / `manhole_titles.py` は上記スクリプトの内部ライブラリ
- `apps/tools/` — 手動実行ツール・初期化アーカイブ（例外: import_latest_manhole_photos.py は import-manhole-photos.yml から、check_mobile_viewport.py は mobile-viewport-check.yml からも呼ばれる）
- `apps/web/` — フロントエンド

## バッチワークフロー規約

`.github/workflows/` を新規作成・変更するときは以下に従うこと。過去に**規約が無いまま各ワークフローが別々に育ち、timeout 未設定・依存の二重管理・クロスリポジトリ依存といった事故要因が溜まった**ため明文化した。

### Supabase と R2 をまたぐ定期処理の置き場所（2027-01-01 に固定）

- **`import-manhole-photos.yml`（Daily Supabase Data Sync）に載せる。** 新しい cron・鍵・ワークフローを増やさない
- **写真館（Amplify）は画面と利用者の操作だけ。** 定期処理のための API や合言葉を足さない
- 公開写真の縮小版は `public-images` ジョブ（`apps/scraper/sync_public_images.py`）が `img.pokefuta.com` の `u/` へ置く・消す。台帳と「消す」印のトリガーは写真館の DB にある
- **このリポジトリから本番 DB へ書いてよいのは、台帳用の関数 `public_image_*` だけ。** ほかの表・関数へは書かない
- 公開バケットの `manhole/image/` は `pages-deploy.yml`、`u/` は上のジョブが持つ。互いの場所を触らない
- 定時実行は予定より数時間遅れることがある。1日1回で足りない処理は、作る前に相談する

### どの家系で作るかを最初に決める

| 家系 | 挙動 | 使いどころ | 例 |
|---|---|---|---|
| **A: 自動マージ** | ブランチ→PR作成→**即 squash マージ**→`gh workflow run pages-deploy.yml` で明示起動 | 毎日確実に本番へ出す必要があるデータ。人のレビューを待たない | `import-manhole-photos.yml` |
| **B: レビュー待ち** | `peter-evans/create-pull-request@v8` で PR を作って放置 | 中身を人が見てからマージしたいデータセット更新 | `update-pokefuta.yml` / `update-design-manholes.yml` |
| **C: 読み取り専用** | 何も書かない。異常時に失敗させるだけ | 監視・検証 | `check-site-stats.yml` / `production-url-check.yml` |

家系AとBが形式的にPRを作るのは `main` が「PR必須」ルールのため。**家系Aは人の目を通らない**ので、壊れた出力がそのまま本番に出ることを踏まえて作ること。ワークフロー冒頭のコメントにどの家系かを明記する。

家系AとBの PR は `github-actions[bot]` が作るので、`pull_request` で起動する検証（`production-url-check.yml` など）は承認待ちのまま走らない（家系Aは即マージされ、ジョブ0個の failure として残る）。**PR に入れる前に必要な検査は、そのワークフローの中で PR 作成より前に実行する。**

### 必ず守ること

- **`timeout-minutes` を必ず書く。** 既定値は6時間で、ハングすると runner をその間占有する
- **Python は `actions/setup-python@v7` + `python-version: '3.11'` で固定する。** ランナー既定の python に依存しない
- **依存は `requirements.txt` に集約する。** ワークフロー内で `pip install <パッケージ名>` を直接書かない（バージョン非固定で上流の破壊的変更をそのまま踏むため）。例外は家系Cの検証専用依存で、`requirements-check.txt` に分けている（playwright を本体に入れると、ブラウザ検査と無関係な日次ジョブ3本が毎回落とすことになる。**バージョンを固定するという規約の意図は分けたファイル側でも守る**）
- **定期実行するワークフローには `concurrency` を付ける。** 手動実行と定時実行の衝突を防ぐ
- **外部リポジトリを `actions/checkout` するときは `ref:` をタグかコミットSHAに固定する。** 以前 `nishiokya/pokefuta` を HEAD で引いてスクリプトを実行しており、相手側の変更で日次ジョブが黙って壊れる状態だった（現在は tracker 側へ移管して解消済み）
- **同じ Supabase テーブルを複数のワークフローから引かない。** 取得は1ジョブに集約する。かつては写真取込とスナップショット生成が同じ `photo` / `visit` を別々に引いていた
- **cron を変更するときは前後のワークフローとの順序を確認する。** `import-manhole-photos.yml`（05:30 JST）→ Pages デプロイ → `check-site-stats.yml`（08:00 JST）→ `mobile-viewport-check.yml`（08:30 JST）は**この順序に依存**しており、崩すと検証が生成を追い越して毎日誤検知する

### テストについて

テストファイルは20個以上あるが **CI で走っているのはごく一部**。ワークフローからスクリプトを呼ぶなら、対応するテストを実行するステップも同じワークフローに入れること。

## ポケふた旅

- `/trip/` のHeroは時間の目安があるエリアから徒歩を優先し、車中心のエリアはHeroに入れず通常リストに残す。同じ移動手段では既存の人気順を保つ。トップページの「1日で回るルート」枠（`generate_top_page.py`）も同じ選び方で4件出し、先頭3件を `/trip/` のヒーローと揃える（2026-12-29。以前は枚数順で車中心も載せていて、おすすめが食い違っていた）。選び方は `visit_durations.recommended_picks` に1本化している。
- スマートフォンのHeroカードは画面幅に収まるグリッドにし、横スクロールさせない（440px未満は2枚まで）。横スクロールのカード（`.hero-picks--scroll`）は使わない。市区町村ランキング（`/municipalities/`）のヒーローはカードを置かず、検索の答え（1位と枚数）の1文と全国の集計を出し、ランキングはその下に枚数順のカードで並べる（2026-12-20）。変更時はPC・SPの両方でカードと写真のはみ出しを確認する。`apps/tools/check_mobile_viewport.py` が `/trip/` を320〜430pxと600・700pxで検査する。

- エリアページの見出しは「◯◯のポケふたN枚の回り方」（検索の「◯◯ ポケふた 回り方」に合わせる。2026-12-29）。冒頭の「回り方のコツ」は順番・所要時間・距離・区間の時間から自動で作る。手で書くのは `trip_areas.json` の `caution`（予約制の施設の中の1枚など、行く前に必ず知っておくことの1文）だけで、コツの先頭と検索結果の説明文の先頭に出す。`/trip/` 一覧のタイトルも「ポケふたの回り方」にし、ヒーローのカードの上に、カードと同じエリアを挙げる「1日で回りやすいのは〜」の1文を置く（検索結果の関連する質問「ポケふたの回りやすい県は？」に答える）。区間の時間は `visit_durations.json` の `next`（A を撮ってから次に B を撮るまでの中央値。寄り道込み）を同じ向きのときだけ使い、`trip_areas.json` の `duration` があるエリアはその地点どうしの区間だけ出す（宇治の予約待ちを目安に見せない）。風景写真の縮小版は 300px 幅なので、大きく1枚ではなくヒーローに小さく数枚並べる。

## 特集の一覧（/features/）

- 一覧ページの役割は「次に行く街を選ぶ」（2026-12-28）。上から、歩いて回れて枚数がいちばん多いエリア1つ → 1日で回れる街（徒歩・バス/自転車・車の切り替え。`dataset/trip_areas.json` と `visit_durations.json` から自動） → 最近の新作 → 楽しみ方 → これまでの新作（年ごとに折りたたみ）の順。集計・ランキングは `/summary/` に任せ、最後のリンク1本だけにする。
- `prefecture` のある特集は新作、無い特集（公園・エリア8選など）は「楽しみ方から選ぶ」に入る。`highlight_until` 中の新作が無い時期も `#new` の欄は消さず、直近の3件を出す（トップの `features/#new` の飛び先）。
