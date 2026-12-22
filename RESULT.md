# Rattle vs Rust 実測評価レポート（フェーズ 1・2）

本レポートは、[`anthropics/rattle`](https://github.com/anthropics/rattle) が Rust に対してどのような点で優れ、どのようなトレードオフを持つかを、先行実験 [`doguabaris/Rattle-vs-Rust`](https://github.com/doguabaris/Rattle-vs-Rust) の未検証ギャップを埋める形で Google Colab（x86-64 Linux）上で実測・検証した結果をまとめたものである。

![Rattle vs Rust 実測比較チャート](charts/rattle_vs_rust_charts.png)

---

## 1. 実験環境・ツールチェーン

全実験は Google Colab CLI（`colab`）経由で確保した同一スペックの x86-64 Linux VM 上で実行した（詳細メタデータ: [`results/env_meta.json`](results/env_meta.json)）。

| 項目 | 値 |
|---|---|
| OS / Kernel | Ubuntu 24.04.5 LTS / Linux 6.6.159+ (`x86_64`) |
| CPU | Intel Xeon @ 2.20 GHz（2 vCPU / 1 コア 2 スレッド、AVX2・BMI2 対応、L3 55 MiB） |
| メモリ / ディスク | 12 GiB RAM（Swap 0 B）/ 226 GiB 空き |
| Rust | `rustc 1.100.1`（LLVM 23.1.5, 2026-11-25, Edition 2024）+ `cargo clippy` |
| Rattle | [`anthropics/rattle`](https://github.com/anthropics/rattle) rev `3237c1496`（[`ngomes82/rattle-toolchain` v0.1](https://github.com/ngomes82/rattle-toolchain/releases/tag/v0.1) を Docker なしでレイヤー展開） |
| Rattle バイナリ SHA-256 | `f33002fbf311d44a0c1d4df229dbcbed5bdb06e401a992fb12f615fdc35747e0` |
| AnTT バイナリ SHA-256 | `33c4f2b6aaa41a14fc6b0e277c8086abe20a2506c3879bb675c713ebd6a6da72` |
| Bazel | `9.3.1` |

---

## 2. 先行実験との差分と検証スコープ

先行実験 [`doguabaris/Rattle-vs-Rust`](https://github.com/doguabaris/Rattle-vs-Rust) は 5 アルゴリズムの実行時間を非常に丁寧に計測していたが、以下の 4 点が未検証であった。本実験ではこれらをすべて直接計測した。

1. **要因分解の欠如（フェーズ 1A・1B）**: 先行実験では境界検査なしの `rattle_native` と境界検査ありの `rust` を比較していた。本実験では `rust_unsafe_avx2`（`get_unchecked` で境界検査を手動除去）および `-C target-cpu=x86-64-v3`（AVX2 揃え）を追加し、「境界チェック除去の効果」と「コード生成器の差」を分離した。
2. **ビルド速度・単相化コストの未計測（フェーズ 1C）**: Rattle が掲げる「高速デバッグビルド／100ms 未満インクリメンタルビルド」と、オプション単相化（Swift 方式の witness 渡し）の効果をジェネリクス負荷（最大 1,920 インスタンス化）で検証した。
3. **証明あり（`proved`）ビルドの未実施（フェーズ 2A）**: 先行実験の Rattle ビルドはすべて `--unproved`（メモリ安全すら無保証）であった。本実験では Bazel + AnTT で実際に契約とループ不変条件・停止性測度を証明した **`rattle_proved`（`o3 = True`）** を生成し、`rattle_unproved`・`rust_safe_avx2`・`rust_unsafe_avx2` と同一マシンで比較した。
4. **安全性・バグ検出力の未検証（フェーズ 2B）**: Rust（`rustc` / `cargo clippy -- -D warnings`）をすり抜ける 6 種類のバグを注入し、Rattle の静的検出率および修正版（正の対照群 6 種）の証明通過率を実測した。

---

## 3. フェーズ 1A：5 アルゴリズム性能ベンチマーク（要因分解）

### 実験条件
* ワークロード: 先行実験と同一（Quick Sort 50 万要素、Merge Sort 50 万要素、Binary Search 100 万要素×25 万クエリ、BFS / Dijkstra 20 万頂点・120 万辺）。
* 計測手順: 論理 CPU 0 固定（`sched_setaffinity`）、ウォームアップ後 3 シード（`42, 2026, 987654321`）× 7 ラウンドのランダム順ペア実行（各構成 21 サンプル、計 126 プロセス・630 計測）。全出力が Python リファレンスおよび先行実験の SHA-256 とバイト一致することを確認済み。
* 生データ: [`results/phase1_perf_raw.csv`](results/phase1_perf_raw.csv) / [`results/phase1_perf_summary.csv`](results/phase1_perf_summary.csv) / [`results/phase1_perf_paired.csv`](results/phase1_perf_paired.csv)

### 実行時間中央値（ms、低いほど高速）

| アルゴリズム | `rust_safe` | `rust_safe_avx2` | `rust_unsafe_avx2` | `rattle_native` (`--unproved`) | `rust_checked_avx2` | `rattle_checked` (`--unproved`) |
|---|---:|---:|---:|---:|---:|---:|
| **Quick Sort** | 72.86 | 74.67 | 67.88 | **67.34** | 74.13 | 74.06 |
| **Merge Sort** | 96.02 | 95.57 | **84.12** | 84.71 | 99.32 | 99.40 |
| **Binary Search** | 81.68 | 78.80 | 82.22 | **75.26** | 79.22 | 82.00 |
| **BFS** | 11.03 | 11.02 | **10.52** | 11.01 | 11.13 | 12.04 |
| **Dijkstra** | 90.91 | 91.14 | 72.38 | **71.59** | 92.82 | 99.64 |

### ペア比較（ブートストラップ中央値比 `A / B`、`< 1.0` で `A` が高速、95% 信頼区間）

| アルゴリズム | `rattle_native / rust_safe_avx2` | `rust_unsafe_avx2 / rust_safe_avx2` | `rattle_native / rust_unsafe_avx2` | `rattle_checked / rust_checked_avx2` |
|---|---|---|---|---|
| **Quick Sort** | **0.9316** [0.906, 0.944] (21:0) | **0.9362** [0.893, 0.951] (21:0) | **0.9877** [0.978, 0.997] (15:6) | 1.0032 [0.989, 1.053] (9:12) |
| **Merge Sort** | **0.8776** [0.873, 0.887] (21:0) | **0.8743** [0.866, 0.896] (19:2) | 1.0083 [0.987, 1.022] (7:14) | 0.9948 [0.972, 1.005] (14:7) |
| **Binary Search** | 0.9539 [0.913, 1.028] (14:7) | 1.0326 [1.003, 1.081] (6:15) | **0.9371** [0.878, 0.975] (15:6) | 1.0251 [1.016, 1.057] (2:19) |
| **BFS** | 0.9912 [0.961, 1.032] (12:9) | **0.9360** [0.898, 0.970] (16:5) | 1.0330 [1.012, 1.074] (5:16) | 1.0993 [1.075, 1.116] (2:19) |
| **Dijkstra** | **0.7956** [0.772, 0.811] (21:0) | **0.7981** [0.782, 0.815] (19:2) | **0.9954** [0.947, 1.045] (11:10) | 1.0845 [1.071, 1.128] (4:17) |

### 要因分解から得られた核心的知見
* **Dijkstra・Merge Sort・Quick Sort で `rattle_native` が `rust_safe` を 7〜20% 上回った主因は「境界チェック除去」である**。Rust 側でも `get_unchecked`（`rust_unsafe_avx2`）にすると、短縮率は Dijkstra `-20.2%` vs `-20.4%`、Merge Sort `-12.6%` vs `-12.2%`、Quick Sort `-6.4%` vs `-6.8%` とほぼ完全に一致し、`rattle_native` と `rust_unsafe_avx2` は互角（`0.988〜1.008`）になる。
* つまり Rattle の優位性は「LLVM より常に魔法のように速い」ことではなく、**Rust では `unsafe` に落として安全性を放棄しないと得られない速度領域（Dijkstra で約 20%・Merge Sort で約 12% 高速）に、Rattle は証明付きの安全なコードのまま到達できる点**にある（実際 `rattle_checked` で実行時検査を有効にすると Dijkstra・BFS では Rust より 8〜10% 遅い）。
* 例外的に **Binary Search** では `rattle_native` が `rust_unsafe_avx2` すら **6.3% 上回った**。この原因はフェーズ 2A の `objdump` 解析で明確に判明した（後述の `cmov` 分岐レス生成）。
* バイナリサイズも顕著に異なる：`rust_safe_avx2` が **4.51 MB**（`.text` 338 KB）なのに対し、`rattle_native` は **149 KB**（`.text` 120 KB）で約 30 分の 1 であった（[`results/phase1_asm_stats.json`](results/phase1_asm_stats.json)）。

---

## 4. フェーズ 1C：コンパイル速度 & ジェネリクス単相化負荷ベンチマーク

### 実験条件
* Rattle の標準ライブラリ（`core..std`）を Bazel `--output_groups=code` で一度事前ビルド（116.30s）し、Rust（事前ビルド済み `libstd` をリンク）と条件を揃えた **クレート単体ビルド時間（`cached`）** と、標準ライブラリごとソースから毎回ビルドする時間（`cold`）の両方を計測した。
* ジェネリクス負荷テスト（[`experiments/phase1_build/gen_generics.py`](experiments/phase1_build/gen_generics.py)）では、`N` 個の構造体型 × `K` 個の 2 引数ジェネリック関数による異なる型ペア呼び出し（288 / 768 / 1,920 通り）を生成し、全構成で実行結果 stdout の一致を確認した。
* 生データ: [`results/phase1_build_speed.json`](results/phase1_build_speed.json)

### ビルド時間比較（秒、3 回中央値または clean / 1 行編集 inc）

| ワークロード（型数×関数数 / インスタンス化数） | `cargo debug` (clean / inc) | `rustc -O0` | `rattle dev` (`--unproved`, cached std) | `rustc -O3` | `rattle -O3` (`--unproved`, cached std) | `rattle -O3` (cold std 込み) |
|---|---:|---:|---:|---:|---:|---:|
| `bench_5algos`（198 行） | 0.487 / 0.220 | 0.253 | **0.050**（**50 ms**） | 0.567 | 0.663 | 4.132 |
| `generics_24x12`（288 通り, 564 行） | 0.434 / 0.314 | 0.248 | **0.082**（**82 ms**） | 0.651 | **0.600** | 3.672 |
| `generics_48x16`（768 通り, 1,228 行） | 0.761 / 0.682 | 0.436 | **0.097**（**97 ms**） | 1.735 | **0.911** | 3.979 |
| `generics_96x20`（1,920 通り, 2,708 行） | 1.673 / 1.940 | 0.967 | **0.199**（**199 ms**） | 3.721 | **2.389** | 5.385 |

### ビルド速度の知見
* **デバッグ／開発イテレーション速度（`--unproved`）**: 標準ライブラリ `.rti` キャッシュ済み条件で、`rattle dev` は `bench_5algos` で **50 ms**、768 インスタンス化でも **97 ms**（100 ms 未満）を達成した。最大負荷（1,920 インスタンス化）では `cargo debug`（inc 1.940s）の **9.7 倍速**、`rustc -O0`（0.967s）の **4.9 倍速** となった。
* **最適化ビルド（`-O3`）でもジェネリクス増加に強い**: 1,920 インスタンス化で `rustc -O3` が 3.721s に膨張する一方、`rattle -O3` は 2.389s（**1.56 倍速**）に抑えられた。
* **注意点（重大なトレードオフ）**: 上記の 50〜199 ms は **`--unproved`（証明なし＝メモリ安全保証なし）** での値である。実際に証明を通すビルド時間は次節（フェーズ 2）に示す通り桁が異なる。

---

## 5. フェーズ 2A：エンドツーエンド証明あり（`rattle_proved` O3）ベンチマーク

### 実験条件
* 先行実験最大の抜け穴であった「`--unproved` ではなく実際に証明を通したバイナリの実行性能」を検証するため、`#![total]`（パニック不在・停止性・配列境界内・整数オーバーフロー不在を全証明）の Binary Search 実行バイナリ [`experiments/phase2_proved_bench/src/main.rt`](experiments/phase2_proved_bench/src/main.rt)（`BUILD.bazel` で `o3 = True`）を Bazel + AnTT でビルドした。
* ワークロード: 65,536 要素のソート済み配列に対する 2,000,000 回クエリ（LCG seed=42）。全 4 バイナリが同一チェックサム終了コード（`80`）を返すことを確認した上で、CPU 0 固定・21 ラウンドのランダム順ペア計測と `binary_search_one` の `objdump -d` 解析を実施した（データ: [`results/phase2_summary.json`](results/phase2_summary.json)）。

### 検証コストとビルド時間

| 項目 | 実測値 | 備考 |
|---|---:|---|
| 初回コールド証明キャッシュ（`//library/core` のみ） | **2,294.5 s（38 分 15 秒）** | 2 vCPU / 12 GiB RAM（公式目安: 12 コアで約 5 分） |
| 初回コールド証明キャッシュ（`//library/std` 含む `//example`） | **4,142.2 s（69 分 02 秒）** | 2 vCPU / 12 GiB RAM（AnTT がメモリ節約のため自動スロットリングしつつ完走） |
| `proved_bsearch` 証明あり O3 初回ビルド（`core` キャッシュ済） | **14.20 s** | `.verdict` 検証込み |
| `proved_bsearch` 1 行変更インクリメンタル証明ビルド | **13.20 s** | `rattle_unproved` は 1.62 s、`rustc -O3` は 0.37 s |
| 証明記述コスト | 本体 53 行に対し **`Invariants.antt` 18 行 + `Lib.antt` 1 行** | 既定タクティク `auto` によりループ不変条件と停止測度のみで全義務を自動証明 |

### 実行性能と `objdump` アセンブリ比較（2,000,000 クエリ、21 ラウンド）

| バイナリ | 中央値 (ms) | IQR [Q1, Q3] (ms) | `rattle_proved` とのペア比 [95% CI] | 勝敗 | `binary_search_one` 命令数 / `jcc` / `cmov` |
|---|---:|---:|---|---:|---:|
| `rust_safe_avx2` | 395.43 | [380.81, 448.74] | **0.6129** [0.604, 0.619] | **21:0** | 38 insns / **6 `jcc`** / **0 `cmov`** |
| `rust_unsafe_avx2` | 405.45 | [379.46, 453.29] | **0.6121** [0.588, 0.619] | **21:0** | 29 insns / **5 `jcc`** / **0 `cmov`** |
| `rattle_unproved` | 241.16 | [231.48, 270.41] | **0.9992** [0.967, 1.015] | 11:10 | 37 insns / **4 `jcc`** / **2 `cmov`** |
| **`rattle_proved`** | **241.82** | [233.00, 268.06] | 1.0000（基準） | — | **37 insns / 4 `jcc` / 2 `cmov`** |

### フェーズ 2A の重要発見
1. **証明の実行時オーバーヘッドは完全にゼロ（0.0%）**: `rattle_proved / rattle_unproved = 0.9992` [0.967, 1.015] であり、`objdump` 上の `binary_search_one` の命令数・分岐数・`cmov` 数も完全に一致した。**先行実験の `--unproved` 性能は、実際に証明を通したバイナリでもそのまま維持される**ことが実証された。
2. **Rattle の検証済み O3 バックエンドは `cmov` による分岐レス化で LLVM より 38.7% 高速化**: `rust_safe_avx2` と `rust_unsafe_avx2` はともにループ内の大小比較に条件分岐（`cmov=0`）を生成したため、ランダムクエリの 50% 分岐予測ミスが支配的になり `get_unchecked` でも速くならなかった（`1.0068`）。一方 Rattle は `cmov` を 2 命令生成してホットループの予測不能分岐を消去し、**安全かつ停止性まで証明されたバイナリで `rust_unsafe_avx2` すら 38.8% 上回った（21 戦全勝）**。

---

## 6. フェーズ 2B：「Rust をすり抜けるバグ」静的検出力テスト（バグ注入 6 種）

### 実験条件
* 6 種類の実務的なシステムプログラミングバグ（[`experiments/phase2_bugs/`](experiments/phase2_bugs)）について、同一ロジックを Rust と Rattle で実装し、以下を比較した。
  * **Rust**: `rustc --edition=2024 -C opt-level=3` および `cargo clippy -- -D warnings`
  * **Rattle（バグ版）**: `bazel build` による形式検証ビルド（検出＝ビルド失敗）
  * **Rattle（修正版・正の対照群）**: バグ箇所のみを修正した Rattle クレートが実際に証明通過＆実行成功することを確認（構文エラー等による偽陽性でないことの担保）

### バグ検出マトリクス（全 6 種 × 正の対照 6 種）

| ID | バグ種別 | `rustc -O3` 検出 | `clippy -D warnings` 検出 | **Rattle (`proved`) 検出** | Rattle 検出時間 | Rattle 修正版（正の対照） |
|---|---|---:|---:|---:|---:|---|
| **B1** | `unsafe` 内の境界外参照（`*arr.get_unchecked(4)` / 長さ 4） | ❌ 未検出 | ❌ 未検出 | **✅ 検出**（`4 < 4` 証明不能） | 8.4 s | **✅ 証明通過**（13.2 s, exit `40`） |
| **B2** | 二分探索の中点オーバーフロー `(lo + hi) / 2` | ❌ 未検出 | ❌ 未検出 | **✅ 検出**（加算オーバーフロー証明不能） | 5.3 s | **✅ 証明通過**（0.8 s, exit `15`） |
| **B3** | 機能仕様バグ（2 要素探索で index 1 を飛ばすオフバイワン） | ❌ 未検出 | ❌ 未検出 | **✅ 検出**（`ensures` 契約違反） | 6.8 s | **✅ 証明通過**（0.7 s, exit `1`） |
| **B4** | 反射律・反対称律を破る不正な `Ord` 実装 | ❌ 未検出 | ❌ 未検出 | **✅ 検出**（`Ord::total` 全順序則違反） | 6.2 s | **✅ 証明通過**（0.8 s, exit `1`） |
| **B5** | 二分探索の無限ループ（`lo = mid` による非停止） | ❌ 未検出 | ❌ 未検出 | **✅ 検出**（停止測度 `hi - lo` 減少不能） | 7.1 s | **✅ 証明通過**（12.7 s, exit `1`） |
| **B6** | 線形リソース（`TxHandle`）の早期 return による解放漏れ | ❌ 未検出 (`#[must_use]` 付でも通過) | ❌ 未検出 | **✅ 検出**（線形型未消費のコンパイルエラー） | **1.2 s** | **✅ 証明通過**（0.7 s, exit `0`） |
| **合計** | **6 クラス** | **0 / 6** | **0 / 6** | **6 / 6（100%）** | 1.2〜8.4 s | **6 / 6 通過（偽陽性 0）** |

### フェーズ 2B の重要発見
* Rust では `rustc -O3` に加えて厳格な `cargo clippy -- -D warnings` を掛けても **6 種類すべてが警告ゼロで通過**した。特に B6（`#[must_use]` を付けても変数束縛後の早期 return で無警告ドロップされる）や B1（`unsafe` 境界外）、B4（不正 `Ord`）は実務でもテストをすり抜けやすい。
* Rattle は **6 種類すべてを静的検査・形式検証段階で 1.2〜8.4 秒で確実に拒否**し、かつバグを直した正の対照群 6 件はすべて証明を通過した。B1 では `unsafe { *arr.get_unchecked(3) }`（範囲内）が**手書き分離論理なしで自動証明を通過**し、`unsafe` を一律禁止せず「正当な `unsafe` だけを通す」設計が実際に機能していることも確認できた。

---

## 7. 総合評価：Rattle が Rust より優れている点と残る制約

### 本実験で実証された Rattle の優位性
1. **「安全性」と「`unsafe` 級パフォーマンス」の両立**: 境界・オーバーフロー検査をコンパイル時証明に押し上げることで、証明の実行時オーバーヘッド 0% のまま `rust_safe` を 7〜39% 上回り（Dijkstra -20%、Binary Search -39%）、`rust_unsafe` と同等以上の性能を達成した。
2. **Rust の型システムを超えたバグクラスの静的排除**: `unsafe` UB・算術オーバーフロー・仕様逸脱・トレイト則違反・非停止ループ・線形リソース漏れの 6 クラスすべてをコンパイル／検証時に 6/6 で検出した（Rust は 0/6）。
3. **`--unproved` 開発ビルドの圧倒的速度と小バイナリサイズ**: 標準ライブラリキャッシュ済み条件で 50〜199 ms（1,920 ジェネリクスインスタンス化で `cargo debug` 比 9.7 倍速）、バイナリサイズも Rust の約 1/30（63〜149 KB vs 4.5 MB）。

### 同時に明らかになった制約・トレードオフ
1. **初回証明キャッシュ構築とインクリメンタル証明の重さ**: 2 vCPU Colab 環境では初回コールド証明に `core` のみで 38 分、`std` 込みで 69 分かかった。キャッシュ後も 1 行変更の証明ビルドに 13.2 秒かかり（`rustc -O3` の 0.37 秒や `rattle --unproved` の 0.05 秒とは別世界）、開発中は `--unproved` で回し CI 等で証明を回す二段運用が必須になる。
2. **証明記述の学習コスト**: 単純な Binary Search でも `Invariants.antt` に 18 行の不変条件・停止測度が必要で、複雑なポインタ操作（例：`core::operations::load`）は自動証明できず手書き分離論理（`by_hand`）を要求される。
3. **プラットフォーム・エコシステム・監査の制約**: x86-64 Linux（AVX2 必須）のみ対応、研究プレビューであり未監査・非メンテナンス、標準ライブラリや外部クレート生態系は Rust に遠く及ばない。

---

## 8. 再現方法

本ワークスペース直下の [`run_all_colab.sh`](run_all_colab.sh) を実行することで、Colab CLI 経由の環境構築からフェーズ 1・2 の全計測・生データ回収までを再現できる。詳細は [`README.md`](README.md) を参照。
