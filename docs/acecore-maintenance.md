# Acecore fork のビルドと検証

このforkは非公式で、Dynmapチームによるサポート・推奨を受けていません。
不具合の窓口は [Acecore Issues](https://github.com/acecore-systems/dynmap/issues) です。
元コードは [webbukkit/dynmap](https://github.com/webbukkit/dynmap) で、著作権表示、
Apache-2.0 の LICENSE、上流 README のカスタムビルド・商標・配布方針を維持します。
現段階は特定サーバーでの検証用ソースとCI整備です。CIからJARを一般配布しません。
公開配布は上流READMEの条件と対応状況を改めて確認する別の判断です。

## ビルド

Git、JDK 21、Gradle wrapper 8.14.8 を使います。Windowsでは `bash gradlew` を
`gradlew.bat` に読み替えてください。

```sh
bash gradlew -PdynmapPlatform=core :DynmapCore:test --no-daemon
bash gradlew -PdynmapPlatform=spigot verifySpigotJar --no-daemon
```

プロファイル省略時は従来のGradle 8用モジュールを構成します。`core` は共有コア/API、
`spigot` はそれらと既存の全Bukkit helper/API/Spigotを構成します。
異なるローダーの初期化を省く仕組みであり、Forge/Fabricの検証成功を意味しません。
共有コアを上流に提案するときは、上流READMEどおり全対象プラットフォームの検証が必要です。
Minecraft 26系は `gradlew-minecraft26` で対象ごとにビルドします。

`mavenLocal()` は明示的な `-PuseMavenLocal` のときだけ有効です。CIは使いません。
既存の Maven Central / Minecraft / MikePrimm / Spigot / CodeMC / Sonatype / JitPack
への参照を維持し、不要なリポジトリ巡回を減らすためCentralとMikePrimmを先にします。
依存の更新は対象を絞った別PRで検証します。SNAPSHOTや動的指定は残っているため、
同じソースでも将来同じ依存が取得できる保証はありません。
`build/reports/acecore/build.json` は実際に解決した依存の座標とSHA-256を記録します。
これは監査記録であり、依存ロックや脆弱性評価の代替ではありません。

版番号は `3.10.0-acecore-<HEADの12桁>[-mc26][-dirty]` です。
Git管理ファイルまたは未追跡ソースの変更がある場合はdirtyを付けます。
`BUILD_NUMBER` による上書きはしません。版番号をリソース処理の入力にして、
コミット後の再ビルドでも plugin.yml / core.yml が更新されるようにしています。
アーカイブ内の日時と順序を固定しますが、依存を含む完全な再現性は未保証です。

`verifySpigotJar` はコアテスト、JAR生成、Jetty/Servlet/S3/bStats/ブラウザ資材の存在、
版番号の整合を検査し、SHA256SUMS.txtとbuild.jsonを出力します。
GitHub Actions は固定SHAのアクション、contents:read、認証情報を残さないcheckoutを使い、
テスト結果と監査記録だけを14日保存します。秘密値・実サーバー設定を必要としません。
この構成は自動デプロイ、Release作成、Maven公開を行いません。

SnakeYAML 2.7は、1文書あたり3,145,728コードポイント、コレクションの別名参照50個、
コレクションのネスト50段という既定の上限を適用します。大きな `markers.yml` や
アンカーを多用する設定は、本番反映前に隔離環境で既存コピーの読み込みを確認します。

## 変更と同期

default branch `v3.0` を安定基点とし、Issueごとの `codex/*` branch/worktreeで作業します。
上流の追従候補はコミットSHAを固定して差分・依存・ライセンスをレビューし、
必要なソースだけを別PRに取り込みます。上流の生成済みJARは取り込みません。
CI成功後もdraft PRで差分と検証範囲を確認し、マージと本番反映を区別します。

| Issue | 独自差分 | 管理方法 |
| --- | --- | --- |
| #1 | R2の境界スナップショットと同一位置マーカーの更新抑制 | 独立PR、回帰テスト・隔離サーバー比較 |
| #2 | Minecraft 26.2候補、helper・モデル・Java/Gradle互換性 | 上流SHAと採否・既知制限を記録する独立PR |
| #3 | ビルド対象選択、CI、版識別、同梱検査、非公式窓口 | この文書とワークフロー |

### Community Edition 3.10.0 の統合

[ce-3.10.0](https://github.com/webbukkit/dynmap/releases/tag/ce-3.10.0)
（`df4a95b3db5fded5a3dd36d263a91e8ae2a8e4d9`）を履歴ごと統合しました。
26.3以降のブロックパレット、26.4のチャンク状態キーと新ブロック、看板・ベッド・鎖・
焚き火などの描画修正、26.xのPaper・Fabric・Forge実装を含みます。
26.2以降の銅ゴーレム像はポーズに対応した独自描画を優先します。

- 通常版はJava 25のクラスを含めず、26系版だけに `paper-helper-26x` を同梱します。
  26.2では配備先が検査する既存名のクラスから同じ26.x実装を継承します。
  旧版用のGradle 8、Forge 1.12.2の独立ビルド、Jetty修正、S3関連処理を維持しています。
- [ビルド手順](../README.md#how-to-build)の通り、26系にはJava 25とGradle 9を使用します。
  Fabric・Forgeの26系モジュール名はコンパイル基準の26.1を表します。
  これらは通常のCI配備対象に含めません。上流の配布用ワークフローも追加しません。
- [従来の隔離試験](minecraft26-validation.md)は旧版の結果です。
  CE統合版のサーバー実機確認は別途必要です。自動配備の対象バージョンを広げる際には、
  対象のサーバーごとに起動、全描画、差分更新、R2を用いた検証を行います。

### 統合前に先行採用した描画修正

`v3.0-community-edition` の `df4a95b3` を確認し、既存Paper系と26.2で共有する修正を選びました。

| 上流 | 取り込んだ修正 |
| --- | --- |
| [6044637a](https://github.com/webbukkit/dynmap/commit/6044637ae4a38d9aa5cd66502fc37a89237e32cd) | `minecraft:` 付きのチャンク状態とStarlightが保存したスカイライトを認識する |
| [d6a257a5](https://github.com/webbukkit/dynmap/commit/d6a257a52367bddf0acc219e235739615d7a0a34) | 回転元に一致するブロック状態がないモデル定義を読み飛ばす |
| [63a11c2b](https://github.com/webbukkit/dynmap/commit/63a11c2b523b21e607ee097be0031b2570813113) | マングローブの葉にバイオーム色を適用する |
| [526a66b9](https://github.com/webbukkit/dynmap/commit/526a66b91e7aeda4b7cd40236ed854bfe94b9043) | 直角回転で生じる水没ブロックの縞、雪付きブロックの上面色、1.21.5以降のクリーキングの心臓を修正する |

## 段階的な稼働検証

1. 読み取り専用で稼働版、Java、設定、拡張プラグイン、エラーを確認し検証先を選ぶ。
2. 同じPaper版の隔離サーバーに新規ワールドを作り、既存地図・R2接続を持ち込まず検証する。
3. 起動、初期レンダー、実ブロック更新、ズーム、境界・スポーン・連携マーカー、停止を確認する。
4. 候補のコミット・版・SHA-256と検証証拠を揃え、本番反映の承認を得る。
5. 現行JAR・設定・連携プラグイン・必要データをバックアップし、復旧可能性を確かめる。
   自動更新が候補JARを上書きしないことも実環境で確認する。
6. 選定した1台だけに反映し、予定された安全な停止/起動で有効化する。
   既存タイル・ワールド・R2オブジェクトを削除しない。
7. エラー、地図更新、利用者影響、R2 originの変更を観測する。
   キャッシュされたHTTP応答やLast-ModifiedだけからPUT件数・料金を断定しない。
8. 起動失敗、描画欠落、連携不具合があれば候補を外し、バックアップJAR/設定へ戻す。
   ロールバック時も停止/起動の時機を確認し、地図を一括再生成しない。

ホスト名、内部パス、認証情報、実プレイヤー情報は公開PR・CI artifactに記載しません。
