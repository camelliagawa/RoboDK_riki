# 引き継ぎ書 : DynPick 力覚センサ 力/モーメント 記録・可視化

> Claude Code での継続作業用ハンドオフ。まず本書と `force_moment_overlay.py` / `plot_force_log.py` を読んでから着手すること。

## 🔖 次セッションの作業ブランチ（毎回ここを最新化する）

- **既定ブランチは `main`**（2026-07-17 に旧既定 `claude/riki-handover-review-g7dngo` から `main` へ切替。全成果は `main` に入っている）。
- **次セッションの作業ブランチ: `claude/gracious-thompson-driwy1`**（2026-12-09。記録の自動再接続は PR #28 でマージ済み。引継書の更新はこのブランチ。未マージなら継続、マージ済みなら `main` から新しいブランチを切る）。
- 使い方:
  - 既定ブランチ `main` から新しいブランチを切って作業する。切ったら**この欄にブランチ名を必ず書き込む**。
  - 作業が済んだら `main` への PR を作成 → マージ。未マージの PR が残っている間は、その PR の head ブランチをそのまま継続してコミットする。
- ルール: **各セッションの終わりに、この「次セッションの作業ブランチ」欄を必ず更新する。**

### 最近の更新（2026-12-09 セッション）
- **センサ通信の途切れで記録が止まらないように改修**（`dynpick_sensor.py` `try_read_wrench` / `force_moment_overlay.py`）。
  - 症状：記録パネルは読み取りエラー1回で自動 Stop していた。12-09 に J6 反転（約115s）の最中に2回止まり、左面が記録されなかった（`force_log_20261209_112938` / `_113229`）。ケーブルにはたるみあり。
  - 新動作：失敗したらその場で1回読み直す → だめならポートを開き直す（0.5s おき、`RECONNECT_INTERVAL_S`）。**零点（tare）は保持**。途切れたサンプルは飛ばして記録を続ける（CSV の t_s にすき間が出る）。
  - 途切れがあった回だけ `<ログ名>_comm.csv`（time_iso, t_s, event=lost/reconnected/recovered, detail）を保存し、パネル／端末に「通信途切れ: 失敗 n 回 / 再接続 m 回」を表示。
  - ⚠ 途切れの前後で値が段差状にずれていたら、零点ではなくケーブルの張力の変化を疑う（`_113229` は右面全体に約3Nのオフセットが乗っていた）。
- 研磨側の調整（砥石の幅方向の片当たり解消、左右の平均荷重をそろえた、合間の力の原因＝CNT100 の丸め）は `handoff_speed_profile_optimization.md` §0.2。
- `world_frame.py` の air 差引は**時刻合わせで波形ごと引く**ので、air は研磨と同じテンポの LS で撮る。研磨中の点と速度が同じで後退量だけ 3→6 mm にした程度なら古い air も使えた（右の相関 0.36・左 0.56）。高速移動の速度を変えたら撮り直す。

### 最近の更新（2026-10-23 セッション, 版 2026-10-23.1）
- **反転（左右境界）検出の不具合修正**（PR #22 マージ済み）: 旧 `detect_flip_split` は記録の中央30〜70%しか探さず、片面途中で記録が止まったログで**接触段差を反転と誤認**→途中から反対側の重力を差し引き「左右で形が違う」偽波形になっていた。新 `detect_flip_split_air` は**空運転の反転段差ベクトル（重力）を手本に記録全体から探す**。反転前後どちらかが空運転の半分未満なら ⚠ 警告。空運転差引・Baselineトグル・境界線・`--sides` に適用。
- ⚠ 空運転が**無い**ときの反転検出は従来どおり（中央30〜70%）。片面ログ＋空運転なしでは誤検出しうる（未対策）。
- 運用: **記録はロボットが両面を終えてから Stop**（途中 Stop で片面ログになった事例 `force_log_20261023_161506`）。
- 研磨側の最新結果と **δ定義の変更（2026-10-01）** は `handoff_speed_profile_optimization.md` §0.4。

### 最近の更新（2026-07-17 セッション）
- PR #1 をマージ（前回までの全成果を既定ブランチへ統合）。
- **既定ブランチを `main` に変更**（旧 `claude/riki-handover-review-g7dngo` から切替。名前がわかりやすいように）。
- 不要ブランチ（旧既定 `claude/riki-handover-review-g7dngo`、PR #1 head `claude/handoff-doc-update-ly2ak8`）を削除。
- ⚠ **各PC（metal2022 / koder）は `main` に切り替えて `git pull` すること**（旧ブランチ削除により古い checkout のままだと pull 不可。※ `git` は必ず `RoboDK_riki` フォルダ内で実行）。更新後 `make_shortcuts.bat` でショートカットを最新化。§2 参照。
- `plot_force_log.py` を **版 2026-07-17.1** に更新: auto-zero のタイトルサフィックスを英語化（日本語フォントの無いPCでの tofu／font 警告スパムを解消。baseline 経路は既に英語 `[baseline-subtracted]`）。
- **過負荷監視 `--force-limit` を追加**（コミット `99f7f51`）: `|F|` がしきい値超過で端末アラーム＋ `<CSV名>_alarms.csv` ＋（`--relay-port` 指定時）USBリレーON。デバウンス/マスク/ラッチ対応。詳細は §5「過負荷監視」。
- **記録パネル `--panel` を追加**（コミット `89c0f8d`）: Tkinter の操作パネル（▶Start でtare→計測開始・しきい値の画面入力・アラーム/ライブのON-OFF切替）。`record_force.bat` の既定に組み込み。詳細は §5「記録パネル」。

> 📌 **コミット由来メモ（履歴を追う人向け）**: 上記 `--force-limit`/`--panel` は 2026-07-17 のコミット `99f7f51`/`89c0f8d` で本ファイルと `force_moment_overlay.py` に反映済み。一方 `handoff_speed_profile_optimization.md` の 2026-07-21 更新（`4fe102b`）は速度カーブ側のみを変更しており、記録側機能とは別コミット・別セッションの成果。両引継書とも内容は `main` で最新。

### 最近の更新（2026-07-16 セッション, 版 2026-07-16.6）
`plot_force_log.py` を報告書向けに強化: 線種の系列別指定（既定 破線/点線/一点鎖線/実線）・操作パネルのカード刷新・軸ラベル編集・力/モーメントの単体クリーン保存（タイトル無し）・凡例重なり回避・Shade/Max pt 既定OFF・**CSVドラッグ&ドロップ**（不正CSVはエラーダイアログ）・**空運転差引の自動化＋Baselineトグル**（`air.csv` 自動検出、`--raw` で無効）・版表示・最新CSVをファイル名日時で判定・サンプル同梱（`samples/force_log_*.csv`, `samples/air.csv`）。

---

## 0. 3行サマリ（まずこれ）

- **RoboDK から実機をリアルタイム駆動できない**（Stream Motion R784 未導入）ので、本番は **ロボット＝ペンダントで KENMA 実行 / 力＝PCで `--no-robodk` 記録**。
- **測定値は工具自重（重力）に支配される**。姿勢ごとに違う重力を消すため、**「包丁付き・砥石だけ逃がした空運転」を1本撮り、`plot_sides`（`--baseline-persides`）で差し引く**のが正解。空運転1本は同じ包丁・同じ角度なら使い回せる（順番を変えてもOK）。
- 直近結果（`..._161538.csv`）: **包丁をしっかり固定したら左右がほぼ均等**（HaR≈2.2N / HaL≈2.1N, 比0.96）。以前の弱く非対称だった主因は固定の甘さ。次は条件を振って比較する段階。
- 可視化は `plot_force_log.py` に成長: **空運転差引・左右サマリ・操作パネル(`--panel`)・デザイン設定(`plot_config.json`)・力/モーメント個別保存(`--save-split`)** まで実装済み。

---

## 1. 目的（ゴール）

FANUC ロボットで包丁の研磨（TORMEK T-8）を行う際に、**DynPick 6軸力覚センサで力・モーメントを測定して記録**し、
**時系列グラフで可視化**する。当初は「RoboDK の 3D ビューに矢印でリアルタイム表示」も狙ったが、
本機はリアルタイム駆動オプションが無いため、**記録＋グラフ化を本線**とする（矢印表示はシミュレーション/接続可能な環境での任意機能として維持）。

---

## 2. 環境・前提

| 項目 | 内容 |
|------|------|
| 設置 | 岐阜県工業技術センター |
| ロボット | FANUC LR Mate 200iD/7L（コントローラ R-30iB、iHMI ペンダント） |
| 力覚センサ | DynPick ZEF-6A100（6軸）。USBシリアル。`COM3` / `921600` |
| 研磨機 | TORMEK T-8 |
| ステーション | `260706_omori_kaiten.rdk`（ロボット / riki_Assem2 / Tormek / 曲線追従プロジェクト HaL・HaR / プログラム KENMA） |
| RoboDK 駆動 | **不可**（Stream Motion R784 未導入。FanucSM ドライバは接続不成立。ネットワークは 192.168.10.1:2000 に ping 疎通OK） |
| 座標系基準 | Kenma point / riki_Assem2 |

### PC 2台構成
- 役割の違いは「**センサが繋がっているか**」だけ。**グラフ化(`plot_force_log.py`)は両PCで動く**（matplotlib さえ入っていればどちらでも見られる）。
- **記録用PC（例: `metal2022`）** … DynPick センサを接続。conda base（`(base)`）に `pyserial`(+`robodk`) あり。ここで力を記録。**グラフも見たいので `matplotlib` を入れておく**（`pip install matplotlib` / conda なら `conda install matplotlib`）。
- **分析用PC（例: `koder`）** … Python 3.12 + `matplotlib`。CSV を受け取ってグラフ化。センサ不要。
- 両PCともリポジトリをクローン済み。**既定ブランチは `main`**（2026-07-17 に旧 `claude/*` ブランチから移行）。
- **各PCを最新の `main` に更新する手順**（`RoboDK_riki` フォルダで実行）:
  ```
  git fetch origin --prune
  git checkout main
  git pull origin main
  ```
  ⚠ 旧ブランチ（`claude/riki-handover-review-g7dngo` / `claude/handoff-doc-update-ly2ak8`）は**削除済み**。PCがそれらを checkout したままだと pull が通らないので、必ず上記で `main` に切り替えること。
- **更新後にデスクトップのショートカットを最新化**: `RoboDK_riki` フォルダの **`make_shortcuts.bat` をダブルクリック**（`record_force` / `plot_force` / `plot_sides` を作り直し。ショートカットは .bat を指すので中身が更新されれば自動的に最新の動作になる）。
- `plot_force_log.py` はスクリプトのあるフォルダ（無ければカレント）の最新 `force_log_*.csv` を自動選択する。CSV をそのフォルダに置けばどちらのPCでも同じ操作で開ける。**記録CSVが1本も無いときは同梱 `samples/` の見本CSVに自動フォールバック**する（＝更新済みなら空でも図が出る）。
  - ⚠ **`plot_force`/`plot_sides` が「CSVが見つかりません」と出る場合** … その PC が古く `samples/` フォルダを持っていない状態。上記の `git pull` で `main` に更新すれば解消する（`samples/force_log_*.csv` が入る）。記録済みなら、その CSV を `RoboDK_riki` フォルダに置けば自動選択される。

---

## 3. 現状（Done）

### 記録・可視化パイプライン（本線）
- **`force_moment_overlay.py`** … 本体。以下のモードを持つ:
  - `--no-robodk`（**本番モード**）… RoboDK を使わずセンサ読み取り＋CSV記録のみ。常時記録。端末にライブ値表示。
    robolink を遅延 import にしたので **robodk 未インストールでも動く**。
  - 既定（RoboDK連携）… `robot.Busy()`＋関節角変化で動作検知し、動作中のみ力/モーメント矢印を RoboDK 3D に描画。
  - `--demo` … センサ無しでダミー波形。描画/記録/グラフの動作確認用。
- **`dynpick_sensor.py`** … DynPick 読み取り。`R` 要求 → 生値(LSB) → `(生値−零点)/感度` で N・N·m 換算。起動時 `tare()` で零点実測。
- **`plot_force_log.py`**（新規）… `force_log_*.csv` から力[N]・モーメント[N·m]を2段の時系列グラフに描画。PNG保存＋表示。統計出力。
- **`record_force.bat` / `plot_force.bat`**（新規）… デスクトップからダブルクリック起動用（PowerShell経由）。

### 確定したパラメータ・調整
- 接続: `DYNPICK_PORT='COM3'` / `DYNPICK_BAUD=921600`。
- 軸校正: `AXIS_MAP_FORCE = AXIS_MAP_MOMENT = [(1, -1), (2, -1), (0, +1)]`（3方向とも押した向きに矢印が伸びるのを確認）。
- 表示スケール: `FORCE_SCALE=7` / `MOMENT_SCALE=200`（矢印表示用。記録には無関係）。
- 矢印基点: `robot.PoseAbs()*SolveFK(Joints,PoseTool)` で参照フレーム非依存の絶対TCP。`BASE_OFFSET_TOOL` で微調整可。
- 動作検知: `MOTION_DETECT='both'`（Busy＋関節角変化のOR）、`MOTION_HOLD_S` で検知後の途切れ防止。
- RoboDK描画の通信断→自動再接続、`UPDATE_RATE=10`。

---

## 4. コード構成メモ

### `force_moment_overlay.py` 主要パラメータ（冒頭に集約）
- `USE_DEMO_SIGNAL` / `USE_ROBODK` … 波形と RoboDK 連携の有無（`--demo` / `--no-robodk`）。
- `DYNPICK_PORT` / `DYNPICK_BAUD` / `TARE_ON_START` / `TARE_SAMPLES`。
- `FORCE_SCALE` / `MOMENT_SCALE` / `*_DEADBAND` / `MAX_ARROW_LEN`（矢印表示用）。
- `UPDATE_RATE` / `EMA_ALPHA` / `ACTIVE_ONLY_WHEN_MOVING`。
- `MOTION_DETECT` / `JOINT_MOVE_DEG` / `MOTION_HOLD_S`（動作検知）。
- `AXIS_MAP_FORCE` / `AXIS_MAP_MOMENT` / `BASE_OFFSET_TOOL`。
- `LOG_CSV` / `LOG_PATH` / `LOG_EVERY`（記録）。

### 主要要素
- `read_wrench(t)` … `(fx,fy,fz,mx,my,mz)` を N, N·m で返す（実センサ or デモ）。
- `DynPickSensor` … シリアル接続・読み取り・`tare()`。
- `ForceLogger` … CSV追記（毎行 flush）。`tcp_pos=None` で位置列は空欄。
- `main_headless()` … `--no-robodk` の本番ループ（読み取り→記録→ライブ表示）。
- `main()` … RoboDK連携ループ（動作検知→読み取り→軸割当→EMA→ワールド変換→矢印→記録）。

### CSV 列
`time_iso, t_s, fx_N, fy_N, fz_N, mx_Nm, my_Nm, mz_Nm, Fmag_N, Mmag_Nm, tcp_x_mm, tcp_y_mm, tcp_z_mm, moving`
- 値は表示用の平滑化/軸割当ではなく **生の物理量(N, N·m)**。`--no-robodk` では TCP位置列は空欄。

---

## 5. 本番運用手順（確定版）

### A. 記録（記録用PC + センサ）
1. DynPick を USB 接続。RoboDK は不要。
2. デスクトップの **`record_force`** をダブルクリック（または `python force_moment_overlay.py --no-robodk --log`）。
3. **「零点測定中…」の間はツールに触れない**（tare）。本番ツール（包丁）装着後に一度やり直すと零点が正確。
4. 「記録開始」表示後、**ペンダントで KENMA を実行**。
   - 初回・調整時は **ペンダント速度オーバーライドを 10〜20%**（`SHIFT`＋`+%/-%` で5%刻み）、まず空中で確認。
   - プログラムの高速移動速度は「曲線追従プロジェクト HaL/HaR → その他の設定 → プログラムイベント → 高速移動速度」。
     研磨作業速度 50 mm/s とは別（移動を落としたい場合はここを 100 等に）。
5. 動作中は力がCSVに記録される（`record_force.bat` 既定で**リアルタイムグラフも別窓表示**）。
   終了は記録ウィンドウで **Ctrl+C** → `force_log_日時.csv` 保存 → **自動でグラフが開く**（`--plot`）。
   ※ リアルタイム/自動グラフには matplotlib が必要（`pip install matplotlib`）。不要なら `--live`/`--plot` を外す。

### B. グラフ化（どちらのPCでも可）
- **記録用PCでそのまま見る場合** … 記録に使ったフォルダには CSV があるので、デスクトップの **`plot_force`** をダブルクリックするだけ。
- **分析用PCで見る場合** … 記録した `force_log_*.csv` を分析用PCの `RoboDK_riki` フォルダにコピー（USB / 共有フォルダ / OneDrive 等）してから同じ操作。
- 共通操作:
  1. デスクトップの **`plot_force`** をダブルクリック（または `python plot_force_log.py`）。
  2. 最新CSVを自動選択し、グラフ表示＋同名PNG保存。ファイル指定は `python plot_force_log.py 〇〇.csv --contact 3.0`。
- どちらのPCでも見られるようにするため、**両PCに matplotlib を入れておく**（記録用PCが未導入なら `pip install matplotlib`）。

### 起動オプション（ファイルを編集せず切替）
`--demo` / `--port` / `--baud` / `--robot` / `--always-on` / `--detect busy|joints|both` / `--log` / `--log-path` / `--no-robodk` / `--no-open` / `--rate` / `--live` / `--plot` / `--panel` / `--force-limit` / `--force-limit-hold` / `--force-limit-mask` / `--force-limit-latch` / `--relay-port`

### 記録パネル（`--panel`）— 画面操作で計測（`record_force.bat` の既定）
`--no-robodk --panel` で **Tkinter の操作パネル**が開く。**自動では始まらず、画面の操作で計測する**：
- **▶ Start / ■ Stop** … Start を押すと**零点測定(tare)してから計測開始**（自動スタートしない）。Stop で保存し、`--plot` 指定時はグラフを開く。再度 Start で新しいCSVに記録。
- **しきい値 |F| ≥ ○ N** … 過負荷しきい値を**画面で入力**（Enter か「適用」）。**計測中もその場で変更可**。既定20N（突入過渡~25Nを踏まえた出発点。工具保護は 15〜30N を実測で調整）。
- **アラーム ON/OFF** … 過負荷監視の有効/無効を**チェックで切替**（OFFで監視停止・リレーOFF）。
- **ライブ表示 ON/OFF** … 力/モーメント時系列の表示を**チェックで切替。既定OFF**（ONで同じ窓に直近30秒を描画。要 matplotlib）。
- 実装は `RecorderApp`（Tk の after ループでセンサ読取・記録・監視。別スレッド不使用）。Tk が無い環境では従来の自動記録(`main_headless`)に自動フォールバック。
- ※ `record_force.bat` は既定で **`--no-robodk --log --panel --plot`**（パネル起動・Stop後にグラフ）。旧来の「起動即・常時記録」が良ければ `--panel` を外す（`--no-robodk --log --live --plot` 等）。

- `--live` … 記録しながら**リアルタイムで力/モーメントを別ウィンドウ表示**（直近30秒を流し表示）。要 matplotlib。
  終了はグラフ窓の **STOPボタン / 窓を閉じる / q キー**（GUIにフォーカスがあると Ctrl+C が効かないため。端末での Ctrl+C も可）。
  ※ ライブ表示中は再描画に時間を取られ実効サンプリングが下がる（50Hz指定で約25Hz）。フル速度で録りたいときは `--live` を外す。
- `--plot` … 記録終了(Ctrl+C)後に**自動でグラフ(`plot_force_log.py`)を開く**。要 matplotlib。指定時はエクスプローラー表示より優先。
- `--no-open` … 記録終了後にCSVフォルダをエクスプローラーで自動表示しない（既定は自動で開く）。
- `--rate` … サンプリング周波数[Hz]。既定は **記録のみ(`--no-robodk`)=50Hz** / RoboDK連携=10Hz。
- ※ `record_force.bat` は既定で `--no-robodk --log --panel --plot`（記録パネル起動＋Stop後グラフ）。`--panel` を外すと従来の起動即・常時記録。

### 過負荷監視（工具・ワーク保護）— `--force-limit`
押し過ぎ・突入で刃/砥石/センサを守るための**ソフト監視**（`--no-robodk` の記録ループに実装）。`|F|`[N] がしきい値以上に一定サンプル連続で達したら**発報**する。
- `--force-limit N` … `|F| ≥ N`[N] で発報。**端末アラーム(ビープ)＋ `<CSV名>_alarms.csv`（時刻・|F|・event=TRIP/clear）＋（`--relay-port` 指定時）USBリレー接点ON**。
- `--force-limit-hold K` … 発報までの連続超過サンプル数（デバウンス。既定3＝約60ms@50Hz。単発ノイズ誤検知を防ぐ）。
- `--force-limit-mask S` … 記録開始からS秒は監視しない（**突入過渡での誤検知回避**。開始直後に~25Nの突入がある場合に有効）。
- `--force-limit-latch` … 一度発報したら**解除（再起動）まで保持**＝リレーON維持。E-stop/HOLD 用の安全側（既定は自動復帰：|F|が下がるとリレーOFF）。
- `--relay-port COMx` … USBリレーのシリアルポート。指定時、発報でリレー接点をON。未指定なら**アラームのみ**（ハード不要で即使える）。
- **しきい値の目安**（実測: 通常の当たり中央4〜11N・正常ピーク~25N突入含む / 異常=40N級スパイク）→ まず `--force-limit 15〜20 --force-limit-hold 3 --force-limit-mask 3` あたりから。
- ⚠ **これは安全定格ではない**（PC＋USB＋Windowsの非決定的遅延）。**人身の安全は必ずハード非常停止（コントローラの安全回路）で担保**し、本機能は工具/ワーク保護のプロセス保護として使うこと。

#### リレー配線（工具保護の推奨構成）
```
DynPick ─USB─▶ PC(force_moment_overlay.py, --force-limit) ─→ 発報でリレーON
                                     │(USBリレーの乾接点)
                                     ▼
                    FANUC「HOLD入力(UOP UI[2])」or デジタル入力(DI)
                                     ▼
                          ロボット制御停止（HOLD=減速停止・復帰可）
```
- **USBリレー**: LCUS-1 系（1ch・5V・CH340のUSBシリアル、数百〜千円台）。既定コマンド `ON=A0 01 01 A2 / OFF=A0 01 00 A1`（9600bps）を `force_moment_overlay.py` 冒頭 `RELAY_ON_BYTES/RELAY_OFF_BYTES` に実装済み。**別型番なら書き換える**。
- **接点の入れ先**: 工具保護なら **HOLD入力(UI[2])** が最適（減速停止・復帰可、TP改造不要）。DI＋TP側 `MONITOR`/割込みで `PAUSE`/`ABORT` でも可。
- **フェイルセーフにするなら**: 断線でも止まるよう **NC接点＋`--force-limit-latch`**（＋必要なら極性反転）で配線。FANUCのI/O配線・入力有効化は**有資格者が実施**。

### `plot_force_log.py` のオプション
- `--baseline 空運転.csv` … **空運転CSVを差し引き、重力/姿勢オフセットを除去**して表示（真の接触力を見る本命）。
  - `--baseline-align` … 記録開始タイミングのズレを**波形(歯)の相互相関で自動整列**してから差引（推奨。LSが同一で尺は同じ・開始位置だけズレるケースに最適）。
  - `--baseline-persides` … 空運転を**右/左の姿勢ブロックに分け、サイドごとに整列**して差引。左右の境界は**J6反転時の重力段差（力ベクトルの中央値の跳び）**で検出し、**反転時刻どうしを合わせて ±2s 微調整**（air の片側が平坦で相関が低いときは微調整なし）。右/左は**時間順**で決める（既定 `--order RL`＝HaR→HaL。左先なら `--order LR`、研磨と空運転で順番が違えば `--air-order`）。`plot_sides.bat` は既定でこれを使用。
    - 研磨側の反転時刻は **空運転の反転段差ベクトル（重力）を手本に記録全体から探す**（`detect_flip_split_air`, 2026-10-23）。以前は記録の中央30〜70%だけを探していたため、片面の途中で記録が止まったログでは**研磨の接触段差を反転と誤認**し、途中から反対側の重力を引いて「左右で形が違う」偽の波形になった。反転後/前の記録が空運転の半分未満なら ⚠ 警告を出す。
    - ⚠ 以前は「生の重力|F|が高いブロック=右」で判定していたが、**零点を取る姿勢（kenma P[1] の J6）を変えると高低が入れ替わり左右を取り違えた**（2026-09-24 に修正）。**kenma の動作や零点姿勢を変えたら air.csv も撮り直す**こと（古い air は零点姿勢が違い使えない）。
  - `--baseline-shift 秒` … 手動で開始点を合わせる（`--baseline-align` を使わない場合）。出力PNGは `*_baselined.png`。
  - ⚠ **空運転は必ず「包丁を付けたまま砥石だけ逃がして」撮ること**。包丁を外すと自重が変わり（実測で約2.3N差）、差引後に包丁重量が“見かけの接触力”として残る。
- `--sides` … 右(HaR)/左(HaL)を自動で分けて**各サイドの|F|統計（平均/中央/p90/最大）と左右比**を表示。`--baseline` と併用で真の左右接触力を比較。
  境界がずれる場合は `--split 秒` で手動指定。（空運転差引＝姿勢ごとゼロなので、これが「左右それぞれ基準ゼロ」の正確版）
- `--auto-zero` … **空運転CSVなし**で各サイドの重力を自分自身から推定して差引（Webツールの「工程ごと自動ゼロ」相当）。
  ⚠ **砥石から離れず押しっぱなしの側（HaR）は姿勢リップルを接触力と誤認して過大に出る**（実測: air差引 HaR0.6N が auto-zero 2.1N）。
  離れる側(HaL)は概ね一致。**正確な左右比較は必ず `--baseline`（空運転）を使うこと**。auto-zero は空運転が全く無いときの目安用。

### 空運転はどれくらいの頻度で必要か
- 重力は**姿勢(W/P/R)だけ**で決まる。**食い込み量/押付け/速度/パス数を変えても姿勢は不変**なので、**同じ包丁・同じ角度なら `air.csv` を使い回せる（砥石を毎回動かす必要なし）**。
- 撮り直しが要るのは **包丁/治具の交換** か **角度(W/P/R)の大きな変更** のときだけ。
- `--contact N` … |F|≥N を加工区間として薄く塗る。
- `--seg-thr N`（既定1.0）… 接触区間の判定しきい値。**区間ごとの平均/最大力・空中ベースラインを表で出力**。
- `--no-seg` … 上記の区間解析を出さない。 / `--no-show` … 画面表示せずPNG保存のみ。
- `--save-split` … **力とモーメントを別々のPNG**（`<名前>_force.png` / `_moment.png`）にも保存。パネルの「Save image」ボタン(Force/Moment/Both)でも保存できる（こちらは操作パネルでの変更を反映）。
- **グラフの見た目（色/範囲/文字）の変更**:
  - コードを触らず変えるなら **`plot_config.json`**（`plot_config.example.json` をコピーして編集、同フォルダに置く。書いた項目だけ上書き）。
  - コード内なら `plot_force_log.py` 冒頭の **`STYLE` 辞書**。
  - 一時的な変更は実行時オプション: `--title` / `--xlim MIN MAX` / `--ylim-force MIN MAX` / `--ylim-moment MIN MAX` / `--figsize W H` / `--dpi`。
  - **`--panel`** … グラフ画面右に**操作パネルを常時表示**（カード状にグループ分けした刷新版）。`plot_force.bat`/`plot_sides.bat` は既定で付与。保存PNGはパネル無しのきれいな図（パネル追加前に保存）。起動中の**版**はタイトルバー／パネル右上／端末先頭に表示。パネルの内容:
    - **Series**（系列ON/OFF・色付きチェック）/ **Elements**（Title・Legend・X-axis・Y-axis・Grid・Shade・**Max pt** の表示ON/OFF。**Shade と Max pt は既定OFF**＝クリーンな図が既定。**air.csv がある時は Baseline** も並び、空運転差引のON/OFFをその場で切替）
    - **View range**（X/F/M に "min max" 入力、空でAuto）/ **Auto range** / **Colors**（Default/Vivid/Warm/Mono。**Mono を押すと成分ごとに線種(X実線/Y破線/Z点線)も自動割当**し、白黒でも区別できる報告書図をワンクリックで作れる）
    - **Line style**（**対象を選んでから**線種指定＝系列ごとに変えられる。対象 `All / X / Y / Z / |·|`（X/Y/Z は力·モーメント両方に効く）→ `Solid/Dashed/Dotted/DashDot`）。**既定線種は X=破線 / Y=点線 / Z=一点鎖線 / 合成=実線**（白黒でも成分を区別できる）
    - **Axis labels**（縦軸・横軸の**表記を自由に編集**。X(時間)/Y force/Y moment に文字を入れて Enter）
    - **Save image**（**Force / Moment を個別のクリーンな単体PNGで保存**。パネル・隣のグラフ・**タイトルは入らない**。保存結果はパネル内にも緑文字で表示）/ **Title**（タイトル文字の変更。**画面表示のみ。保存画像には入らない**）
  - **凡例**は上段・下段とも、データに重ならないよう上側に余白を自動確保して配置。
  - **CSVのドラッグ&ドロップ**: グラフ領域に `force_log_*.csv` をドロップすると、その場で読み込み直して差し替え表示（`--panel` の内容・空運転差引ON/OFFも引き継ぐ）。force_log 形式でない/データが無いCSVは**表示を変えずエラーダイアログ**を出す。※ Qt バックエンド（Anaconda 既定）で有効。効かない場合は `set MPLBACKEND=QtAgg` で起動、または PyQt5 を導入。
  - **空運転差引の自動化**: フォルダに `air.csv`（`air.csv.csv` 可）を置くと、起動時に自動検出して**既定で空運転差引ON**（重力/姿勢オフセット除去。サイド別整列＝研磨順に依存しない）。生データを見たいときは `--raw` で起動、または実行中はパネルの **Baseline** チェックでON/OFF切替。air.csv は CSVと同じフォルダ／スクリプト／作業フォルダ／`samples/` から探す。
  - 恒久設定(STYLE/plot_config.json)の追加キー: `show_title/legend/xaxis/yaxis/grid/shade`（`show_shade` 既定False）, `annotate_max`（最大点の表示・既定False）, `force_xaxis`（力グラフにもTime[s]軸）, `ls_fx`…`ls_mmag`（系列ごとの線種。既定は破線/点線/一点鎖線/実線）。
  - 各名称の変更: `title`, `force_ylabel`, `moment_ylabel`, `xlabel`, 凡例 `label_fx`…`label_mmag`（パネルの Axis labels でも編集可。日本語にするなら `font_family` も指定）。
  - 日本語ラベルにするなら `font_family` を `"Meiryo"` 等に（Windows）。`plot_config.json` は Git管理外。

### 補助ツール（センサのみ、RoboDK不要）
- `python dynpick_check.py --list` / `--scan-baud` / ライブ表示 … ポート・ボーレート確認、最大値からスケール目安。
- `python dynpick_calib.py --port COM3 --baud 921600` … 対話式で各ツール軸を押して `AXIS_MAP` を決定。

### （任意）RoboDK 矢印表示
`python force_moment_overlay.py --always-on` 等。ただし本機は RoboDK が実機を駆動/監視できないため、
矢印はシミュレーション姿勢に対して出る（実機位置とはズレる）。手押しでの軸/向き確認には有用。

---

## 6. 残タスク（To Do）

- [x] 実センサ接続 / 接続確認 / 軸校正 / スケール調整 / 基点見直し / API安定化
- [x] 動作検知の強化（Busy＋関節角フォールバック、`--detect`）
- [x] CSV記録（`--log`、`ForceLogger`）
- [x] RoboDK不要の記録モード（`--no-robodk`、`main_headless`）
- [x] 時系列グラフ生成（`plot_force_log.py`）＋デスクトップ起動（`*.bat`）
- [x] RoboDK駆動可否の確定（Stream Motion R784 未導入 → 不可）
- [x] **実研磨データの取得と検証**（2026-07-16, `..._124230.csv` / `..._131010.csv` の2本）。主要知見:
      - tare良好（開始/終了の空中 |F|≈0.1N、ドリフト無し）。
      - **測定値は工具自重（重力）オフセットに支配されている**（最重要）。位相1(HaR)は |F|≈8N が136秒続くが、
        **実機では包丁は砥石から離れている**（作業者確認）。つまりこの8Nは研磨力ではなく、
        開始時と違う姿勢に工具（包丁＋治具）が回り込んだことによる自重の投影。
      - 開始1回の tare は開始姿勢の重力しか消せず、HaR/HaL の研磨姿勢では最大8N級の見かけ力が残る。
        位相2(HaL)は姿勢が約180°反転して自重投影が変わり |F|≈1.5N。**生の数値からは左右の接触力を判断できない**。
      - 検証: 2本のCSVを時刻で差し引くと位相1の8Nが約0.9Nに相殺（＝共通の重力成分）。空運転差引で消える見込み。
- [x] **空運転(空研)ベースラインの取得**（2026-07-16, `..._133012.csv`, 砥石に一切非接触）。
      位相1(HaR)で非接触でも |F|≈6.0N・Mx≈-0.24・リップルまで出る → **プラトー/リップルは自重＋姿勢＋慣性で、研磨力ではない**と確定。
- [x] 差引の2課題を解明:
      (1) 空運転6.0N vs 研磨8.3N の約2.3N差は、**空運転で包丁を外したため**（自重が抜けた）。→ 空運転は**包丁付き・砥石だけ逃がして**撮る。
      (2) 空運転270s vs 研磨276s の尺差は **LS同一なので動作は同尺、記録開始ボタンのタイミング差だけ**。→ 一定シフトで整列可能。
- [x] **差引ツール群を実装**: `--baseline-align`（相互相関で開始ズレ整列, −4.9s/相関0.98）、`--baseline-persides`（右/左の姿勢ブロックを姿勢で対応づけ個別整列＝**研磨順を変えても空運転1本でOK**）、`--sides`（左右サマリ）、`--auto-zero`（空運転なし・簡易/HaR過大に注意）。
- [x] **包丁付き空運転で真の接触力を確認**（2026-07-16, `air.csv.csv` + `..._142905/150321/152234/161538`）:
      - 包丁の固定が甘い頃: HaR≈0.6N / HaL≈1.1N（右がほとんど当たっていない）。切込みを増やしても右は変化せず → 位置ズレを疑い。
      - **包丁をしっかり固定 (`161538`)**: **HaR≈2.2N / HaL≈2.1N、比0.96 でほぼ均等**。接触力も約3倍。→ **固定の甘さが主因だった**。
- [ ] **【次はここ】条件を振って比較**（固定を確実にした状態で）… 押付け/速度/パス数などを変えつつ、毎回 `plot_sides` で
      左右比・接触力レベルを記録。狙いの研磨量に対して力が適正か、左右均等が保てるかを詰める。空運転は使い回し可（`air.csv`）。
- [ ] **（必要なら）左右の微調整** … 差引後の左右比が崩れたら、刃の砥石中心に対する位置/反転軸・`HaR=CNT30`/`HaL=CNT60`の不一致を点検。
- [ ] **感度/零点の実機校正（任意・精度向上）** … `dynpick_sensor.py` の `DEFAULT_SENS_*` は出荷特性値。
      厳密な絶対値が要るなら既知荷重で校正。相対変化・傾向を見る用途なら現状で十分。
- [ ] **モーメント向きの検証（任意）** … 必要なら既知トルクで確認。
- [ ] **拡張候補（任意）** … 加工区間の自動判定・集計、複数CSVの比較グラフ、Excel向け集計、数値テキスト表示。
- [ ] **CSV受け渡しの省力化（任意）** … 共有フォルダ/OneDrive に `force_log_*.csv` を保存する運用。

---

## 7. 注意点・既知のリスク

- **RoboDK からの実機駆動は不可**（Stream Motion 未導入）。RoboDK 接続を前提にした自動記録（Busy/関節角検知）は
  本機では効かないため、本番は必ず `--no-robodk`（常時記録）を使う。
- `force_log_*.csv` は Git 管理外（`.gitignore`）。PC間はファイルコピーで受け渡す。**グラフは両PCで見られる**（matplotlib が両方に必要）。記録用PCで直接見るならコピー不要。
- 軸マッピング・感度はセンサ取付向き/個体依存。**取付を変えたら必ず再校正**。
- `--no-robodk` の CSV は TCP 位置が空欄（実機位置は取れない）。力と位置を対応付けたい場合は時刻でプログラム工程と突き合わせる。
- 記録は毎行 flush なので Ctrl+C で止めても残る。長時間で間引くなら `LOG_EVERY` を上げる。
- グラフの軸ラベル/凡例/操作パネルの文字は既定で英語（matplotlib の日本語フォント欠落で豆腐化するのを避けるため）。日本語にするなら `plot_config.json` の `font_family` を `"Meiryo"` 等に設定。
- **空運転(`air.csv`)は「包丁付き・砥石だけ逃がす」で撮る**。包丁を外すと自重が変わり差引が狂う。撮り直しが要るのは包丁/治具交換・角度(W/P/R)大変更時のみ（食い込み/速度/順番の変更では不要）。
- `plot_sides.bat` は同フォルダの `air.csv`(または`air.csv.csv`)を自動使用。Windowsで拡張子非表示のまま "air.csv" と付けると `air.csv.csv` になる点に注意（両方許容済み）。
- 記録中の `--live` はGUIにフォーカスがあると Ctrl+C が効かない → **STOPボタン/窓を閉じる/qキー**で終了。

---

## 8. 関連ファイル

- `force_moment_overlay.py` … 本体（記録 + RoboDK矢印 + DynPick接続 + `--no-robodk` + **過負荷監視 `--force-limit`**）。過負荷監視は `ForceLimitMonitor`（発報・デバウンス・ラッチ・sidecarログ）と `SerialRelay`（USBリレー出力）で実装。
- `dynpick_sensor.py` … DynPick シリアル読み取り・LSB→N/Nm 換算。`python dynpick_sensor.py` でセルフテスト（HW不要）。
- `plot_force_log.py` … CSV → 力/モーメント時系列グラフ（matplotlib）。**空運転差引(`--baseline*`)・左右サマリ(`--sides`)・自動ゼロ(`--auto-zero`)・操作パネル(`--panel`)・個別保存(`--save-split`)・デザイン設定(STYLE/`plot_config.json`)** を内蔵。関数: `make_figure`(線ハンドル返す)/`add_control_panel`/`apply_baseline`*/`estimate_baseline_shift`/`detect_phase_split`/`side_summary`/`auto_zero`/`save_axes_region`。
- `plot_config.example.json` … デザイン変更のテンプレート。`plot_config.json` にコピーして編集（同フォルダ）。`plot_config.json` は Git管理外。
- `record_force.bat` / `plot_force.bat` … デスクトップ起動用（ショートカットを作って使う）。`record_force.bat` は **`--panel` 付き＝記録パネル（Startボタン・しきい値入力・アラーム/ライブ切替）**で起動。`plot_force.bat` も `--panel` 付き（表示側パネル）。
- `plot_sides.bat` … 最新の研磨CSVを `air.csv`（空運転）でサイド別差引＋左右サマリ表示（`--sides --auto-baseline`）。**空運転を `air.csv`（`air.csv.csv` も可）としてフォルダに置く**だけ。無ければ auto-zero にフォールバック。分岐はPython側(`--auto-baseline`)なので.batに特殊文字を入れず堅牢。
- `make_shortcuts.bat` … デスクトップに `record_force` / `plot_force` / `plot_sides` ショートカットを自動作成（最初に一度ダブルクリック）。
- `dynpick_check.py` … 接続・スケール確認ツール（RoboDK不要）。
- `dynpick_calib.py` … 軸校正ツール（対話式）。
- `calibration_guide.md` … 校正/運用の手順書。
- `samples/force_log_20260716_161538.csv` … 動作確認・見本用のサンプルCSV（実測データ）。記録CSVが1つも無いとき `plot_force_log.py` はこれを自動で開く。
- `samples/air.csv` … 見本用の空運転CSV。サンプルを開くと自動で空運転差引が効く（実運用では作業フォルダに `air.csv` を置く）。
- `requirements.txt` … `pyserial`（記録）/ `matplotlib`（グラフ）。`robodk` は矢印表示時のみ。
- `.gitignore` … `__pycache__/` `*.pyc` `force_log_*.csv` `plot_config.json`（ただし `samples/` の見本CSVは追跡）。
- `.gitattributes` … `*.bat` を CRLF で取り出し（cmd 互換）。

---

## 9. Claude Code への依頼例

- 「研磨と空運転のCSVを渡すので、`--baseline-persides --sides` で左右の接触力を出して。」
- 「条件違いの複数CSVを1枚のグラフに重ねて比較したい。」
- 「パネルに『線ごとに色を選ぶボタン』や『凡例の位置変更』を追加して。」
- 「押した方向と符号が合わないので `AXIS_MAP_FORCE` を修正して。」

---

## 10. このセッション(2026-07-16)で実装した主な追加

- 記録: `--rate`(headless既定50Hz) / `--live`(STOPボタン等で終了) / `--plot`(終了後自動グラフ) / `--no-open` / 保存後にフォルダを開く。
- 差引: `--baseline` `--baseline-align` `--baseline-persides`(反転時刻で整列) `--order`/`--air-order` `--baseline-shift` / `--sides` `--split` / `--auto-zero`(空運転なし簡易) / `--auto-baseline`(air.csv自動検出, `plot_sides.bat`用)。
- デザイン: `STYLE`辞書 + `plot_config.json` + 実行時オプション(`--title/--xlim/--ylim-*/--figsize/--dpi`) + **操作パネル`--panel`**（系列/要素ON-OFF・範囲・配色・線種・個別保存・タイトル変更）。
- 出力: `--save-split`（力/モーメント個別PNG）/ 最大点のON-OFF。
- ツール: `plot_sides.bat`（左右比較ワンクリック）/ `make_shortcuts.bat`（`record_force`/`plot_force`/`plot_sides`）/ `plot_config.example.json`。
- プロセス知見: **測定は重力支配→空運転差引が必須**、**包丁の固定を確実にしたら左右均等(≈2.2N)**。
