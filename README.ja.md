# BotRanch

[English](README.md) | 日本語

[![BotRanch CI](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml/badge.svg)](https://github.com/RoCEPool/BotRanch/actions/workflows/ci.yml)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)

BotRanch は、ロボット工場のシミュレーションと Physical AI 向けデータパイプラインです。
工場フロアをテキストまたは音声で記述すると、BotRanch がその記述を検証済みのシーンに
コンパイルし、ロボットアームと AMR をフレーム単位でシミュレーションし、クリアランスと
衝突を検査し、World State と合成センサデータを出力し、結果を Blender でレンダリングします。
出力先はローカルディスクまたは [RoCEPool](https://github.com/RoCEPool/rocepool-fs)
のマウントを選べます。

本リポジトリは **Community Technology Preview** です。実行可能なエンジニアリング基盤であり、
本番用のシミュレータではありません。結果を利用する前に
[現状と制約](#現状と制約) をお読みください。

## 収録内容

| 段階 | ディレクトリ | 内容 |
|---|---|---|
| MVP | `01_MVP_and_V2/MVP/` | 3 自由度アームのデータ生成。Blender の有無を問わず動作（Blender がない場合はモックの `bpy` を使用） |
| V2 | `01_MVP_and_V2/V2/` | 共通の運動学コア、Blender デモシーン、1080p プレビューレンダラ |
| V3 | `02_V3/` | YAML で 4〜12 面を設定できる多面体アーム、360 度のカメラ周回 |
| V4 | `03_V4_RoCEPool/` | 4 本アームの制御チャンバーモデル、POSIX ストレージバックエンド、RoCEPool ベンチマーク |
| V5 | `04_Physical_AI_V5/` | シーンコンパイラ、物理ランタイム、FastAPI サービス、Web UI、Blender 工場レンダラ |
| データ | `05_Simulation_and_Telemetry/` | クリアランス時系列のサンプル |
| ドキュメント | `06_Design_Documents_and_Business_Plan/`、`04_Physical_AI_V5/docs/` | 英語版と日本語版の設計文書 |

各段階は独立しており、それぞれのテストを持つため、設計の変遷を段階ごとにたどれます。
現在の開発対象は V5 です。

## マイルストーン

BotRanch は明確な段階を経て開発されてきました。各段階のフォルダの先頭には、目標、成果物、
完了を定めるテスト、制約、次の段階へ引き継いだ内容をまとめたマイルストーン文書
（`00_マイルストーン.md`、英語版は `00_MILESTONE.md`）があります。

| マイルストーン | 段階 | 期間 | 状態 | 文書 |
|---|---|---|---|---|
| M1 | MVP | 2026-07-20〜2026-07-21 | 完了 | [01_MVP_and_V2](01_MVP_and_V2/00_マイルストーン.md) |
| M2 | V2 | 2026 年 7 月〜10 月 | 完了 | [01_MVP_and_V2](01_MVP_and_V2/00_マイルストーン.md) |
| M3 | V3 | 2026 年 7 月〜10 月 | 完了 | [02_V3](02_V3/00_マイルストーン.md) |
| M4 | V4 と RoCEPool 統合 | 2026 年 7 月〜10 月 | 完了 | [03_V4_RoCEPool](03_V4_RoCEPool/00_マイルストーン.md) |
| M5 | Physical AI V5 | 2026-10-25〜 | 進行中 | [04_Physical_AI_V5](04_Physical_AI_V5/00_マイルストーン.md) |

## V5 の仕組み

```
description (text or voice)
        |
        v
  scene_compiler.py   ->  scene.json   (factory size, robots, AMRs, obstacles, clearance)
        |
        v
  physical_runtime.py ->  world_state.jsonl, trajectory.csv,
        |                 depth_*.npy, lidar_*.json, validation.json
        v
  factory_blender.py  ->  factory.mp4  (Blender consumes the simulated motion)
```

- **シーンコンパイラ。** 英語または中国語の記述から、工場の寸法、アームの台数、AMR の台数、
  安全クリアランスを読み取り、検証します（床面 8〜200 m × 6〜200 m、アーム 1〜30 台、
  AMR 0〜30 台、クリアランス 0〜3 m）。ロボットのワークセルが収まらないレイアウトは拒否します。
- **物理ランタイム。** ナノ秒のタイムスタンプを持つ、決定論的なフレーム単位のシミュレーションです。
  衝突検査は、ロボットのリンクと他のリンク・AMR・障害物の間、および AMR 同士、AMR と障害物の
  間を対象とします。深度画像と 360 本のレイによる LiDAR 点群は、解析的なレイキャストで生成します。
- **サービスと UI。** `app.py` は `POST /api/jobs`、`GET /api/jobs/{id}`、ファイルの
  ダウンロード、`POST /api/transcribe`（OpenAI の音声認識）を提供します。Web UI では、
  記述を録音または入力し、書き起こしを編集し、720p〜4K、12〜60 FPS、1〜120 秒、
  Cycles サンプル数 8〜512 を選んでから、ジョブの状態を確認できます。
- **ストレージ。** 既定のバックエンドは `/mnt/rocepool` にある RoCEPool の FUSE マウントを
  前提とし、マウントがなければ失敗します（フェイルクローズ）。ローカル出力は明示的に
  選択する必要があります（`local_demo`）。

## 参照実装

設計文書のうち 3 つの部分を、テスト付きのソフトウェア参照実装として V5 に実装しています。
それぞれの README（英語）に、対象範囲と対象外の内容を記載しています。

| パッケージ | 実装内容 | 使用している代替実装 |
|---|---|---|
| [`decode_loop/`](04_Physical_AI_V5/decode_loop/README.md) | 第1期の連続デコード閉ループ：1 回の投入、制約付き動作文法による token ループ、バージョン付き動作、実行ゲート、フィードバック、再計画 | モデルの代わりにテーブル駆動の方策。ワークステーションはシミュレーション |
| [`two_tier/`](04_Physical_AI_V5/two_tier/README.md) | エッジ・クラウド間のコントロールプレーン：署名付き・有効期限付きのタスクグラフ、シミュレーションのエビデンス、エッジ側ゲート、ローカルの安全検査、オフライン時の動作 | 30B と 7B のモデルの代わりにルールベースのプランナ。両層を 1 プロセスで実行 |
| [`distributed_render/`](04_Physical_AI_V5/distributed_render/README.md) | 複数ノードのレンダリング：フレームのシャード分割、リースロック、再試行、クラッシュ後の引き継ぎ、検証付きの決定論的マージ | 1 台のマシン上の worker プロセス。ソフトウェアのプレビューレンダラ |

```bash
cd 04_Physical_AI_V5
python -m decode_loop.run_cases --cycles 200
python -m two_tier.run_demo
python -m distributed_render.cli run-local /tmp/botranch_job --workers 3 --seconds 4
```

## クイックスタート

CI で使用している Python のバージョンは 3.12 です。

```bash
git clone https://github.com/RoCEPool/BotRanch.git
cd BotRanch
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
```

### Blender なしでシミュレーションを実行する

```bash
cd 04_Physical_AI_V5
python -c "from scene_compiler import compile_scene; from physical_runtime import generate; \
generate(compile_scene('20 m x 12 m factory, 5 robot arms, 3 AMR, 500 mm clearance'), 'demo_simulation', fps=30, seconds=2)"
```

`demo_simulation/` に、`scene.json`、`world_state.jsonl`、`trajectory.csv`、深度と
LiDAR のサンプル、`validation.json`（フレーム数、最小クリアランス、衝突フレーム、
使用した手法）が出力されます。

### Web サービスを起動する

```bash
cd 04_Physical_AI_V5
export BLENDER_BIN=/path/to/blender        # Blender 4.x, needed for rendering
export OPENAI_API_KEY=...                  # optional, only for voice input
export BOTRANCH_OUTPUT_ROOT=/mnt/rocepool/botranch   # default
uvicorn app:app --host 0.0.0.0 --port 8080
```

`http://localhost:8080` を開きます。RoCEPool のマウントがないマシンでは、ストレージの
メニューで **Local validation mode** を選んでください。ブラウザでマイクを使うには
HTTPS または localhost が必要です。API キーはサーバ側にのみ置かれます。認証、TLS、
レート制限なしでこのデモサーバを公開しないでください。

### RoCEPool マウント上でストレージのベンチマークを行う

```bash
cd 03_V4_RoCEPool
python benchmark_storage.py --rocepool /mnt/rocepool --size-mb 16 --iterations 5
```

このベンチマークは、ローカルディスクとマウントの両方に同じデータを書き込み、fsync し、
読み戻して SHA-256 で検証し、それぞれの MiB/s の中央値を報告します。RoCEPool のパスが
マウントポイントでない場合は実行を拒否します。詳細は
[ROCEPOOL_INTEGRATION.md](03_V4_RoCEPool/ROCEPOOL_INTEGRATION.md) を参照してください。

### 以前の段階

各段階には個別のガイドがあります（英語）：[V2](01_MVP_and_V2/V2/README_MACOS.md)、
[V3](02_V3/README_MACOS_V3.md)、[V4](03_V4_RoCEPool/README_MACOS_V4.md)。

## デモ動画

各段階の `demo/` フォルダに 1080p の参考動画があります。

| 段階 | 動画 | 長さ |
|---|---|---|
| V2 | `01_MVP_and_V2/V2/demo/BotRanch_V2_Demo_1080p.mp4` | 30 秒、30 FPS |
| V3 | `02_V3/demo/BotRanch_V3_Demo_1080p.mp4` | 30 秒、30 FPS |
| V4 | `03_V4_RoCEPool/demo/BotRanch_V4_Demo_1080p.mp4` | 30 秒、30 FPS |
| V5 | `04_Physical_AI_V5/demo/BotRanch_V5_Telemetry_Dashboard_1080p.mp4` | 12 秒、20 FPS |

V2、V3、V4 の動画は本リポジトリのプレビュースクリプト（`render_preview_1080p.py`、
`render_preview_v3.py`、`render_preview_v4.py`）で生成したもので、再現できます。
V5 のテレメトリダッシュボードは目標とするダッシュボードの視覚的な参考であり、V5 の
コードが出力したものではありません。深度と LiDAR のパネルは説明用の表示です。

## テスト

```bash
python 01_MVP_and_V2/MVP/test_runner.py
python 01_MVP_and_V2/V2/test_runner_v2.py
python 02_V3/tests/test_runner_v3.py
python 03_V4_RoCEPool/tests/test_runner_v4.py
python 03_V4_RoCEPool/tests/test_storage_backend.py
python -m pytest -q 04_Physical_AI_V5/test_app.py 04_Physical_AI_V5/tests
```

CI はプッシュとプルリクエストのたびに、これらをそのまま実行します。新たにレンダリング
した動画を検査するテストは、先に動画を生成しない限りスキップされます（例：
`02_V3/run_v3_all.sh`）。Blender が必要なテストはありません。

## ドキュメント

すべての文書に英語版があり、日本語版はその隣の `ja/` フォルダにあります。

| 文書 | 日本語版の場所 |
|---|---|
| 第1期 単一モデル連続デコード設計書 | `04_Physical_AI_V5/docs/ja/` |
| 四隅カメラ三次元配置図 | `04_Physical_AI_V5/docs/ja/` |
| 7B エッジ + 30B AWS 2層アーキテクチャ設計書 | `06_Design_Documents_and_Business_Plan/ja/` |
| Supermicro 標準ハードウェア構成 | `06_Design_Documents_and_Business_Plan/ja/` |
| MVP macOS インストール・実行手順書 | `01_MVP_and_V2/ja/` |

エッジ推論ボックスのコンセプト図は英語表記のみで、`04_Physical_AI_V5/docs/` にあります。

設計文書は目標とするアーキテクチャを記述しています。工場のエッジに置く小規模な
リアルタイムモデルが最終的な実行権限を持ち、クラウドの大規模モデルがシミュレーションと
スケジューリングを担い、RoCEPool が共有データプレーンとなる構成です。このアーキテクチャの
制御フローは、ソフトウェア参照実装として本リポジトリに実装されています
（[参照実装](#参照実装) を参照）。モデル、エッジ側ハードウェア、複数ノードへの配備は
含まれていません。

## 現状と制約

CI で検証している内容：すべてのソースファイルがコンパイルでき、MVP、V2、V3、V4、
ストレージの往復テスト、V5 のシーンコンパイラ・物理ランタイム・API・デコードループ・
2 層コントロールプレーン・分散レンダリングのテストに合格すること。

本リポジトリで **検証していない** 内容：

- Blender のヘッドレスレンダリング。CI ではレンダリングを実行していません。
- 実際の RoCEPool マウント、および RDMA や AWS EFA のカウンタ。RoCEPool の性能測定結果は
  主張していません。
- 実際の複数ノードでの動作。フレーム分配、worker の再試行、リースロック、決定論的な
  マージは `distributed_render/` に実装し、1 台のマシン上の複数プロセスでテストして
  いますが、3 ノードや RoCEPool マウント上では実行していません。Blender のシャード
  モードは未実行で、Web サービスは引き続き単一 worker のジョブを投入します。
- 設計上のモデルとデバイス。デコードループと 2 層コントロールプレーンは、モデルの
  代わりにルールベースの代替実装を、シミュレーションしたワークステーションに対して
  動かしています。学習済みモデル、FPGA や ASIC、ネットワーク転送、安全 PLC は
  ありません。

シミュレーション自体の制約：

- 工場のジオメトリは合成したものであり、運動学は説明用です。較正済みの産業用ロボット
  モデルではありません。
- 衝突検査は離散的で、カプセルの中心線、球、軸平行ボックスを用います。連続的な検査や
  メッシュ精度の検査ではありません。
- 深度と LiDAR は単純化した形状に対する解析的なレイキャストであり、Blender のメッシュ
  レベルのセンサシミュレーションではありません。
- 指定したクリアランスは検査・報告するためのしきい値であり、衝突のない軌道を保証する
  ものではありません。
- 記述から読み取るのは、工場の寸法、アームの台数、AMR の台数、クリアランスのみです。
  組立順序などの詳細な指示はコンパイルされません。

詳細は [OPEN_SOURCE_READINESS.md](OPEN_SOURCE_READINESS.md) と
[V5 の README](04_Physical_AI_V5/README.md)（いずれも英語）を参照してください。

## プロジェクトの経緯

開発は 2026 年 7 月に始まり、2026 年 11 月に BotRanch の名称で統合されました。元の Git 履歴は
存在せず、ここにある各段階はアーカイブされたリリーススナップショットから再構成したものです。
詳細は [PROJECT_HISTORY.md](00_Project_Overview/PROJECT_HISTORY.md) を参照してください。
`00_Project_Overview/SOURCE_MANIFEST.csv` には、リポジトリ内の全ファイルのサイズと
SHA-256 が記載されています。

## コントリビューション

Issue とプルリクエストを歓迎します。コントリビューションは英語で行い、上記のテスト
コマンドがすべて通ることを確認してください。

## ライセンス

Apache License 2.0。[LICENSE](LICENSE) と [NOTICE](NOTICE) を参照してください。

RoCEPool、AWS、Blender、Supermicro、NVIDIA などの名称は各所有者に帰属し、本リポジトリでは
各コンポーネントを識別する目的でのみ使用しています。
