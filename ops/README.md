# 独自版の起動時更新

対象は systemd で管理し、start.sh が JARFILE に Paper のファイル名を直接指定する構成。現在の対象版は 1.20.1、1.21.4、1.21.8、1.21.11 と 26.2。対象を増やす場合は先に該当する Paper で動作を検証する。

1. フォークの v3.0 への push でビルド検証が成功したコミットを固定する。差分と互換性を確認し、クリーンなコピーで通常版と 26.2 版の verifySpigotJar を実行する。各回の build/reports/acecore/build.json を別々に保存し、revision、dirty が false、版と SHA-256 を照合する。JAR は一般公開しない。
2. 管理者専用の非公開ディレクトリに dynmap_release.py と、コミットの完全な SHA を名前とするサブディレクトリを用意する。サブディレクトリには legacy.jar と mc26.jar を置く。次の形式の current.json を用意する。instances は対象と、更新元として確認した JAR の SHA-256 だけを列挙する。未知のファイルを自動で登録しない。

```json
{
  "revision": "<40桁のコミットSHA>",
  "sha256": {"legacy": "<通常版のSHA-256>", "mc26": "<26.2版のSHA-256>"},
  "instances": {"example": ["<確認済みの旧版SHA-256>"]}
}
```

3. 別ディレクトリで各対象の python3 -IB dynmap_release.py example を実行し、選択された版と ready または current を確認する。初回は systemd の対象サービスごとに ExecStartPre=-/usr/bin/python3 -IB <管理用ディレクトリ>/dynmap_release.py example --apply を追加し daemon-reload する。以後は両方の成果物を配置してから current.json を同じファイルシステム上で原子的に置換する。起動時のネットワーク通信は発生しない。
4. 次回通常起動時に JAR とデータを backups 以下に保存してから JAR だけを原子的に置換する。設定や保存先は変更しない。検証失敗時は既存 JAR を維持し、systemd の先頭のマイナス指定により起動処理を続ける。ログで更新結果、実際の有効化バージョン、エラー、地図の更新を確認する。手動で Paper を切り替える場合は事前に必ず手順 3 の版選択を確認する。
5. 障害時は対象を instances から除外して再適用を止め、通常の停止手順を経て、該当世代のバックアップから旧 JAR を権限とハッシュを確認して戻す。Paper の版も旧 JAR と互換性があることを確認する。設定やデータの復元が必要な場合だけ data.tar を別の場所に展開して差分を確認する。起動後に手順 4 の確認を繰り返す。

ローカル試験は python -B ops/test_dynmap_release.py で実行できる。
