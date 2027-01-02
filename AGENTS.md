- ヘッダーのマークは `apps/web/assets/brand-mark.svg`、faviconは `apps/web/assets/brand-icon.svg`（別の絵）。写真館と同時に更新し、`docs/shared-brand-icon.md` を参照する。

manhole_titles.jsonは手動で更新している
dataset/manhole_featured_photos.json は図鑑の代表写真を手動選定する `{manhole_id: photo_id}`。未指定・無効・非公開なら最新公開写真へ自動フォールバックする
dataset/design_manhole_overrides.json はユーザー投稿を既存図鑑へ紐付ける `canonical_ref` と、`category`・`work` などの手動分類に使う。設置場所の一覧が無いもの（野球など）は `tags` に dataset/manhole_groups.json の slug を書く（例 `"tags": ["carp"]`。旧い `category: sports`・`work` は残してあるが、写真館のタグには使わない）
dataset/manhole_groups.json は手動更新（デザインふた投稿に付けるタグ＝グループの台帳。`catalog` は設置場所の一覧がある作品で、紐付いた投稿（`canonical_ref`）に自動で付く。`open` は一覧が無いもので、overrides の `tags` で手で付ける。`parent` は1段だけ。Pages のデプロイで `generate_character_work_pages.py` が `api/design_manhole_tags.json` に書き出し、写真館の /design-manholes が読む。slug は写真館の URL に入るので、出したあとは変えない）
dataset/prefecture_events.json は手動更新（都道府県ページに出す開催中スタンプラリー等のリンク。end_date 過ぎは日次再生成で自動非表示）
dataset/affiliate_links.json は楽天と英語・繁体字の KKday の掲載設定。ページ別の実験と k11 の点検は apps/tools/affiliate/README.md を参照。日本語の県ページは pref_atlas_v2 の期間中は baseline を維持する。
dataset/pokemon_plush_links.json は手動更新（ポケモンのページ（日本語）に「ぬいぐるみを楽天ブックスで探す」（広告・楽天アフィリエイト）を出すポケモンと検索語。GA4 でアクセスの多いポケモンのページを選び、楽天ブックスにそのポケモンのぬいぐるみがあることを確かめてから足す。2026-11-28 に上位20匹で始めた。様子を見て、商品の一覧を出す（楽天の商品検索 API）かを決める）
dataset/pokemon_park.tsv は手動更新（ポケモン公園。開園したら1行足し、manhole_id に園内のポケふたの番号を書く（公園との対応は距離で推さない）。status が open で manhole_id がある公園は、マンホール詳細ページに「ポケモン公園の中」の札と欄が出る。同じ蓋を特集 dataset/features/pokemon-parks.json の manholes にも足す（test_pokemon_parks が両方の食い違いを検査）。出典 official_url はポケモン公式か自治体のページ。2026-12-20 時点で6県13か所）
ポケモン公園の見学可能時間に制限がある場合は、公式情報で確認して `dataset/pokemon_park.tsv` の末尾の任意列 `viewing_hours`（季節別時間など）、`viewing_hours_note`、`viewing_hours_url`（公式の利用時間）、`viewing_hours_verified_at`（YYYY-MM-DD）に記載する。未確認は空欄（制限なしとは表示しない）。詳細ページの冒頭と公園欄に表示する。
dataset/pokemon_representatives.json は手動更新（ポケモンごとの代表のマンホール `{ポケモン名: マンホールID}`。manhole-ai の Tools/pokemon-rep で選び、export_reps.py の出力を入れる。生成物ではないので上書き・削除しない。トップの「人気のポケモンから探す」、/pokemon/ のカード、ポケモンのページの上の1枚と og:image のように1枚だけ出す所で使い、ポケモンのページの一覧は全部出す。代表が対象外・非公開なら最新公開写真へ自動フォールバックする）
dataset/prefecture_visit_guides.json は手動更新（県ページの設置場所案内・回り方・公式出典・確認日）。参照する全IDが設置済みである場合だけ表示する。設置場所名と住所は既存データから生成し、移動時間などは公式情報を確認して記載する
pokefuta.ndjsonはapps/scraperで更新している
latest-manhole-photos.json と docs/api/*.json は import-manhole-photos.yml が Supabase から日次一括生成（画像DL込み。pokefuta.com アプリの /api/manholes・/api/site-stats は docs/api を読む。手動で回すときだけ `/import-photos` スキル）
訪れた人のひとこと（公開訪問の visit.comment を原文で。詳細ページの「口コミから」チップと「訪れた人のひとこと」の元）も同じジョブが読むが、**リポジトリにはコミットしない**（非公開に戻したひとことが公開の Git 履歴に残り続けるため）。artifact「manhole-reviews」（2日で消える）に上げ、pages-deploy.yml が build/ に引く。pages-deploy.yml は日次ジョブの一番新しい main の実行の artifact だけを使い、取れない日（口コミの取得失敗を含む）は古い実行に戻らず口コミの欄なしで出る。数字だけ・定型文の除外とチップの言い回しは `apps/scraper/manhole_reviews.py`。非公開に戻したひとことは次のデプロイまで残る
都道府県ページは `docs/latest-manhole-photos.json` を生成時に読み、写真掲載率・投稿写真・写真募集状態を47都道府県共通テンプレートへ静的に埋め込む
都道府県ページから pokefuta.com への導線は `from=data&pref=<県slug>` を付ける（県がない場合は `from=data` のみ）。同一GA4プロパティ内の内部UTMは使わず、クロスドメインリンカーと着地側の `source_app=tracker` / `p_data_referral` で分析する。`pref` のGA4送信・投稿までの引き継ぎは写真館側の対応が別途必要。GA4の `content_id`・`photo_state`・`surface` はカスタムディメンションとして登録して分析する
GA4 は `apps/web/assets/analytics.js` から初期化し、`data.pokefuta.com` だけで送信する。各HTMLや生成スクリプトに gtag ローダーや独自の `trackEvent` を直書きしない
イベント発生箇所は `surface` で表し、GA4の流入元予約語 `source` をカスタムイベント引数に使わない

## AdSense

AdSense はPVと検索流入の多い `data.pokefuta.com` を最初の導入先とする。
導入目的は収益最大化ではなく広告配信・計測の学習。
広告によってサイト本来の検索・閲覧体験や `pokefuta.com` への導線を損なわないことを優先する。

- 全画面広告、ビネット広告、画面固定アンカー広告は使わない。
- 広告は都道府県ページと詳細ページの本文中に各1枠程度とし、トップページには原則置かない。日本語トップで試す場合は、ギャラリーの後に手動広告を1枠だけ置く。`ADSENSE_HOME_SLOT` を設定したビルドで配信し、AdSense 側で対象サイトのアンカー広告をオフにする。
- AdSenseサイト確認コードと `ads.txt` を `data.pokefuta.com` で正しく配信し、デプロイ後に実サイトで確認する。
- 審査前にプライバシーポリシー、問い合わせ先、運営者情報を確認し、不足があれば整備する。
- 広告枠はレイアウトシフトを起こさないよう表示領域を予約し、Core Web Vitalsへの影響を確認する。
- GA4の既存イベント、`pokefuta.com` へのクロスドメイン計測、同意・プライバシー方針を壊さない。
- Googleアカウントへのログイン、氏名・住所・支払い情報の入力、規約同意、審査リクエストの
  最終操作はユーザー本人が行う。そこまで進んだら作業を止め、必要な操作を具体的に案内する。

## 共通About

- `pokefuta.com/about` を `pokefuta.com` と `data.pokefuta.com` 共通のAbout・お問い合わせページの正本とする。
- 両ドメインを「姉妹サイト」と表現せず、同じサービス内の「ポケふた写真館」と「ポケふた図鑑」として扱う。
- 運営者名は `nishiokya` と表記する。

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
- `apps/tools/` — 手動実行ツール・初期化アーカイブ（例外: import_latest_manhole_photos.py は import-manhole-photos.yml からも呼ばれる）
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
- **依存は `requirements.txt` に集約する。** ワークフロー内で `pip install <パッケージ名>` を直接書かない（バージョン非固定で上流の破壊的変更をそのまま踏むため）
- **定期実行するワークフローには `concurrency` を付ける。** 手動実行と定時実行の衝突を防ぐ
- **外部リポジトリを `actions/checkout` するときは `ref:` をタグかコミットSHAに固定する。** 以前 `nishiokya/pokefuta` を HEAD で引いてスクリプトを実行しており、相手側の変更で日次ジョブが黙って壊れる状態だった（現在は tracker 側へ移管して解消済み）
- **同じ Supabase テーブルを複数のワークフローから引かない。** 取得は1ジョブに集約する。かつては写真取込とスナップショット生成が同じ `photo` / `visit` を別々に引いていた
- **cron を変更するときは前後のワークフローとの順序を確認する。** `import-manhole-photos.yml`（05:30 JST）→ Pages デプロイ → `check-site-stats.yml`（08:00 JST）は**この順序に依存**しており、崩すと検証が生成を追い越して毎日誤検知する

### テストについて

テストファイルは20個以上あるが **CI で走っているのはごく一部**。ワークフローからスクリプトを呼ぶなら、対応するテストを実行するステップも同じワークフローに入れること。

## ポケふた旅

- `/trip/` のHeroは時間の目安があるエリアから徒歩を優先し、車中心のエリアはHeroに入れず通常リストに残す。同じ移動手段では既存の人気順を保つ。下の一覧（目安あり・目安まだの両方）も 徒歩 → バス・自転車 → 車 の順に並べ、同じ移動手段では人気順。トップページの「1日で回るルート」枠（`generate_top_page.py`）も同じ選び方で4件出し、先頭3件を `/trip/` のヒーローと揃える（2026-12-29。以前は枚数順で車中心も載せていて、おすすめが食い違っていた）。選び方は `visit_durations.recommended_picks` に1本化している。
- スマートフォンのHeroカードは画面幅に収まるグリッドにし、横スクロールさせない（440px未満は2枚まで）。横スクロールのカード（`.hero-picks--scroll`）は使わない。市区町村ランキング（`/municipalities/`）のヒーローはカードを置かず、検索の答え（1位と枚数）の1文と全国の集計を出し、ランキングはその下に枚数順のカードで並べる（2026-12-20）。変更時はPC・SPの両方でカードと写真のはみ出しを確認する。`apps/tools/check_mobile_viewport.py` が `/trip/` を320〜430pxと600・700pxで検査する。
- エリアページの見出しは「◯◯のポケふたN枚の回り方」（検索の「◯◯ ポケふた 回り方」に合わせる。2026-12-29）。冒頭の「回り方のコツ」は順番・所要時間・距離・区間の時間から自動で作る。手で書くのは `trip_areas.json` の `caution`（予約制の施設の中の1枚など、行く前に必ず知っておくことの1文）だけで、コツの先頭と検索結果の説明文の先頭に出す。`/trip/` 一覧のタイトルも「ポケふたの回り方」にし、ヒーローのカードの上に、カードと同じエリアを挙げる「1日で回りやすいのは〜」の1文を置く（検索結果の関連する質問「ポケふたの回りやすい県は？」に答える）。区間の時間は `visit_durations.json` の `next`（A を撮ってから次に B を撮るまでの中央値。寄り道込み）を同じ向きのときだけ使い、`trip_areas.json` の `duration` があるエリアはその地点どうしの区間だけ出す（宇治の予約待ちを目安に見せない）。風景写真の縮小版は 300px 幅なので、大きく1枚ではなくヒーローに小さく数枚並べる。

- `dataset/design_manhole_lids.json` は公開投稿IDごとの蓋の切り抜き範囲（正規化bbox＋画像寸法）。更新手順は `docs/design-manhole-photo-presentation.md`。投稿者名は公開レコードから表示時に取得し、この台帳・生成HTML・Gitに保存しない。
