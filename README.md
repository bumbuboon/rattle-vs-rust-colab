# Rattle vs Rust 比較実験（Google Colab CLI 再現スイート）

Anthropic の形式検証指向システム言語 [`anthropics/rattle`](https://github.com/anthropics/rattle) が Rust に対してどのような点で優れているかを、Google Colab（x86-64 Linux / AVX2）上で再現可能な形で比較・実測したリポジトリです。

## 先行実験・参照リポジトリ

* **先行実験**: [`doguabaris/Rattle-vs-Rust`](https://github.com/doguabaris/Rattle-vs-Rust) — 5 アルゴリズム（Quick Sort / Merge Sort / Binary Search / BFS / Dijkstra）の実行速度を Rattle（`--unproved`）と Rust で 420 回ペア計測。
* **言語本体**: [`anthropics/rattle`](https://github.com/anthropics/rattle)（rev `3237c1496`）
* **事前ビルド済みツールチェーン**: [`ngomes82/rattle-toolchain` v0.1](https://github.com/ngomes82/rattle-toolchain/releases/tag/v0.1)（Colab 上で Docker なしにレイヤー展開して利用）

先行実験では Rattle 側がすべて `--unproved`（証明スキップ）かつ Rust 側がすべて `safe`（境界チェックあり）であったため、本実験では以下を追加検証しました。

1. **フェーズ 1（要因分解・ビルド速度）**: `unsafe` Rust（`get_unchecked`）と AVX2 揃え（`-C target-cpu=x86-64-v3`）を追加した 6 構成ベンチマーク、`objdump` 解析、および最大 1,920 通りのジェネリクス単相化ビルド速度比較。
2. **フェーズ 2（証明あり性能・バグ検出力）**: Bazel + AnTT で実際に証明を通した **`rattle_proved`（`o3 = True`, `#![total]`）** の実行速度・アセンブリ比較、および Rust をすり抜ける 6 種類のバグ注入テスト（＋修正版 6 種の正の対照群）。

---

## 実験設定の概要

* **実行環境**: Google Colab CPU VM（Intel Xeon @ 2.20 GHz, 2 vCPU, AVX2, 12 GiB RAM, Ubuntu 24.04.5 LTS）
* **比較バージョン**: `rustc 1.100.1`（LLVM 23.1.5, Edition 2024）vs Rattle rev `3237c1496` / Bazel `9.3.1`
* **計測方法**: 論理 CPU 0 固定（`sched_setaffinity`）、ウォームアップ＋ランダム順ペア比較（21 サンプル、ブートストラップ 95% 信頼区間）、全出力の SHA-256 / 終了コード完全一致検証。

---

## 主要結果サマリー

### 1 枚サマリーカード（日本語 / English）

![Rattle vs Rust 実測比較（日本語）](charts/rattle_vs_rust_x_card.png)

![Rattle vs Rust Benchmark (English)](charts/rattle_vs_rust_x_card_en.png)

### 詳細比較チャート

![Rattle vs Rust 実測比較チャート](charts/rattle_vs_rust_charts.png)

詳細な数値・信頼区間・アセンブリ解析・制約の考察は **[`RESULT.md`](RESULT.md)** にまとめています。インタラクティブ HTML 版グラフは [`charts/rattle_vs_rust_charts.html`](charts/rattle_vs_rust_charts.html) です。

1. **性能要因分解（フェーズ 1A）**:
   * `rattle_native`（`--unproved`）は `rust_safe_avx2` より Dijkstra で **20.4% 高速**、Merge Sort で **12.2% 高速**、Quick Sort で **6.8% 高速**（各 21:0 で勝利）。
   * ただし Rust 側も `get_unchecked`（`rust_unsafe_avx2`）にすると Dijkstra・Merge Sort・Quick Sort でほぼ互角（比 `0.988〜1.008`）となり、Rattle の優位性は **「Rust で `unsafe` を書いて得られる速度に、境界チェックなしの設計で到達できる点」** にあることが判明。
2. **証明あり O3 バイナリの性能と分岐レス最適化（フェーズ 2A）**:
   * 実際に契約・ループ不変条件・停止性を証明した `rattle_proved`（Binary Search 200 万クエリ）は `rattle_unproved` と **完全に同一速度・同一アセンブリ（比 `0.9992`, 実行時オーバーヘッド 0%）**。
   * Rattle の検証済み O3 バックエンドが `cmov` による分岐レス化を行った結果、`rattle_proved`（241.8 ms）は `rust_safe_avx2`（395.4 ms）および `rust_unsafe_avx2`（405.5 ms）を **約 38.7% 上回った（21:0）**。
3. **バグ静的検出力（フェーズ 2B）**:
   * `unsafe` 境界外アクセス、`(lo + hi) / 2` オーバーフロー、機能仕様オフバイワン、不正 `Ord`、二分探索の無限ループ（`lo = mid`）、線形リソース漏れの 6 種類に対し、**`rustc -O3` と `cargo clippy -- -D warnings` は 0 / 6 検出**、**Rattle（証明あり）は 6 / 6 検出**（修正版の正の対照群 6 種はすべて証明通過）。
4. **ビルド速度とトレードオフ（フェーズ 1C・2A）**:
   * `--unproved`（std キャッシュ済）の dev ビルドは **50〜199 ms** と極めて高速（1,920 ジェネリクスインスタンス化で `cargo debug` 比 **9.7 倍速**）。
   * 一方で証明ありビルドは初回コールドキャッシュ構築に 2 vCPU 環境で **38 分（`core` のみ）〜69 分（`std` 込み）**、キャッシュ後の 1 行変更インクリメンタル証明でも **13.2 秒** を要する。

---

## ディレクトリ構成

```text
.
├── README.md                           # 本ファイル（概要・先行実験リンク・再現手順）
├── RESULT.md                           # 詳細実験レポート
├── LICENSE                             # MIT License
├── run_all_colab.sh                    # Colab CLI 経由の一括再現スクリプト
├── charts/
│   ├── rattle_vs_rust_x_card.png       # SNS 共有用 1 枚サマリーカード（日本語, 1280×720）
│   ├── rattle_vs_rust_x_card_en.png    # SNS 共有用 1 枚サマリーカード（English, 1280×720）
│   ├── rattle_vs_rust_x_card.html      # サマリーカード HTML ソース（日本語）
│   ├── rattle_vs_rust_x_card_en.html   # サマリーカード HTML ソース（English）
│   ├── rattle_vs_rust_charts.png       # 詳細結果グラフ（静的 PNG）
│   └── rattle_vs_rust_charts.html      # 詳細結果グラフ（自己完結 HTML/SVG）
├── scripts/
│   ├── setup_colab.py                  # Rattle toolchain (v0.1) 展開 + Rust 導入
│   ├── run_phase1.py                   # フェーズ 1A/1B（要因分解ベンチ + objdump）
│   ├── run_phase1c_build.py            # フェーズ 1C（ビルド速度・ジェネリクス負荷）
│   ├── run_phase2.py                   # フェーズ 2A/2B（proved ベンチ + バグ注入 6 種）
│   └── analyze_results.py              # 回収済み生データのローカル再集計
├── experiments/
│   ├── phase1_perf/                    # main_safe.rs / main_unsafe.rs / main_native.rt
│   ├── phase1_build/                   # gen_generics.py
│   ├── phase2_proved_bench/            # 証明あり O3 Binary Search (Rattle + Rust 対照)
│   └── phase2_bugs/                    # バグ注入 6 種（Rust + Rattle バグ版/修正版）
└── results/                            # Colab から回収した生データ（CSV / JSON）
```

---

## 再現手順

前提: `colab` CLI（`google-colab-cli`）が認証済みであること（`colab sessions` が通る状態）。

```bash
# フェーズ 1・2 を Colab VM 上で一括再現し、結果を results/ に回収して VM を自動停止
./run_all_colab.sh

# 高メモリ/多コア GPU VM（例: L4）が使える場合は引数で指定可能（初回証明キャッシュが大幅に短縮）
./run_all_colab.sh rattle-repro --gpu L4

# 回収済みデータのローカル再集計
python3 scripts/analyze_results.py
```

> **注意**: 無料枠の 2 vCPU Colab VM ではフェーズ 2 の初回 `//library/core` 検証キャッシュ構築に約 38 分かかります。セッション制限時間（約 70〜90 分）内に完走するため、フェーズ 2 は `//library/std` ではなく `//library/core` のみに依存する構成にしています。
