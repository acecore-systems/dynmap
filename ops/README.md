# 独自版の起動時更新

対象は systemd で管理し、start.sh が JARFILE に Paper のファイル名を直接指定する構成。現在の対象版は 1.20.1、1.21.4、1.21.8、1.21.11、26.2、26.3。26.2 と 26.3 では両方のヘルパーを含む mc26 を使う。対象を増やす場合は先に該当する Paper で動作を検証する。

## 自動配備

acecore-systems/dynmap の v3.0 へのマージを含む push で、GitHub Actions が通常版と 26.2 / 26.3 版をビルドする。各ジョブは verifySpigotJar の検証結果と埋め込み版を確認し、リポジトリ変数 DYNMAP_RELEASE_PUBLIC_KEY の RSA 公開鍵を使って暗号化する。公開される配備用 artifact の内容は release.enc だけ。PR や手動実行の成果物は配備に使わない。

本番の dynmap-pull.timer が約10分ごとに GitHub API から先端 SHA を確認する。既に配備済みなら終了する。新しい先端に対する指定ワークフローの push 実行全体が成功し、運用中の版から早送りできる場合だけ両方の artifact を取得する。nightly.link は公開 artifact ID による転送だけに使い、取得した ZIP の SHA-256 を GitHub API の digest と照合してから開く。復号時に AES-GCM でコミットと種別を確認し、両版と全対象の事前検証後に current.json を原子的に切り替える。JAR の置換は次回の通常起動時。自動再起動は行わない。

### 初期設定と障害対応

- Python 3 と python3-cryptography を用意する。下記の手動手順で管理ディレクトリを初期化し、所有者を root、モードを 0700 とする。RSA 3072 bit の秘密鍵を管理ディレクトリの recipient.pem に 0600 で生成し、対応する公開鍵だけを PEM 形式で GitHub の上記変数に登録する。秘密鍵をリポジトリや Actions に送信しない。
- 管理ディレクトリに pull_release.py と dynmap_release.py を置き、dynmap-pull.service.in の @RELEASE_DIR@ を管理ディレクトリの絶対パスに置換する。dynmap-pull.service と dynmap-pull.timer を systemd に登録し、daemon-reload 後に systemctl enable --now dynmap-pull.timer を実行する。受信処理自体の更新は管理者が別途行う。
- journalctl -u dynmap-pull.service と systemctl list-timers dynmap-pull.timer で確認する。GitHub API の制限、転送失敗、片方の検証失敗、配備中の先端変更があれば現在の予約を維持し、次周期に再試行する。成果物の保持期限は14日。期限切れの場合は同じ push 実行を全ジョブ再実行する。
- 配備を止める場合は timer と service を停止する。切り戻し時は before-<コミットSHA>.json と backups を確認し、自動取得を停止した状態で対象の旧版を戻す。世代ディレクトリとバックアップの容量は定期的に確認する。

## 初回または手動での準備

1. フォークの v3.0 への push でビルド検証が成功したコミットを固定する。差分と互換性を確認し、クリーンなコピーで通常版と 26.2 / 26.3 版の verifySpigotJar を実行する。各回の build/reports/acecore/build.json を別々に保存し、revision、dirty が false、版と SHA-256 を照合する。JAR は一般公開しない。
2. 管理者専用の非公開ディレクトリに dynmap_release.py と、コミットの完全な SHA を名前とするサブディレクトリを用意する。サブディレクトリには legacy.jar と mc26.jar を置く。次の形式の current.json を用意する。instances は対象と、更新元として確認した JAR の SHA-256 だけを列挙する。未知のファイルを自動で登録しない。

```json
{
  "revision": "<40桁のコミットSHA>",
  "sha256": {"legacy": "<通常版のSHA-256>", "mc26": "<26.2 / 26.3版のSHA-256>"},
  "instances": {"example": ["<確認済みの旧版SHA-256>"]}
}
```

3. 別ディレクトリで各対象の python3 -IB dynmap_release.py example を実行し、選択された版と ready または current を確認する。初回は systemd の対象サービスごとに ExecStartPre=-/usr/bin/python3 -IB <管理用ディレクトリ>/dynmap_release.py example --apply を追加し daemon-reload する。以後は両方の成果物を配置してから current.json を同じファイルシステム上で原子的に置換する。起動時のネットワーク通信は発生しない。
4. 次回通常起動時に JAR とデータを backups 以下に保存してから JAR だけを原子的に置換する。設定や保存先は変更しない。検証失敗時は既存 JAR を維持し、systemd の先頭のマイナス指定により起動処理を続ける。ログで更新結果、実際の有効化バージョン、エラー、地図の更新を確認する。手動で Paper を切り替える場合は事前に必ず手順 3 の版選択を確認する。
5. 障害時は対象を instances から除外して再適用を止め、通常の停止手順を経て、該当世代のバックアップから旧 JAR を権限とハッシュを確認して戻す。Paper の版も旧 JAR と互換性があることを確認する。設定やデータの復元が必要な場合だけ data.tar を別の場所に展開して差分を確認する。起動後に手順 4 の確認を繰り返す。

ローカル試験は python -B ops/test_dynmap_release.py で実行できる。
