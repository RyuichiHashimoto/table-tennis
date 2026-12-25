# 公開用データのバックアップ

公開サーバが毎日バックアップを作り、Synology NAS がそれを取りに行く。
サーバから NAS へは書き込めないので、サーバに侵入されても NAS のバックアップは消されない。

| 場所 | 残す件数 | スクリプト |
|---|---|---|
| 公開サーバ `backups/` | 7 | `scripts/backup-prod.sh` |
| NAS | 30 | `scripts/nas-pull-backup.sh` |

対象は PostgreSQL（動画の管理情報も含む）。動画の管理情報は以前は SQLite の `tt_analyzer.db` にあったが、PostgreSQL へ移した（[db-migration.md](db-migration.md)）。
**動画ファイルと `.env.prod` は含まない。** `.env.prod` はパスワード管理ソフトなどに控えておく。

以下の `<...>` は自分の環境に合わせて読み替える。

## 1. 公開サーバ

`make prod-deploy` で公開した後、一度手動で実行する。

```bash
./scripts/backup-prod.sh
```

成功したら `crontab -e` で毎日 3:30 に実行する。

```
30 3 * * * <リポジトリのパス>/scripts/backup-prod.sh >> $HOME/table-tennis-backup.log 2>&1
```

サーバの時刻が日本時間かは `timedatectl` で確認する。

## 2. NAS (DSM)

1. 共有フォルダ `table-tennis-backup` を作る。
2. コントロールパネル → 端末と SNMP で SSH を有効にし、管理者ユーザーで NAS に SSH 接続する。
3. 専用の鍵を作り、公開鍵を表示する（パスフレーズは空）。

   ```bash
   sudo mkdir -p -m 700 /root/.ssh
   sudo ssh-keygen -t ed25519 -f /root/.ssh/table-tennis-backup
   sudo cat /root/.ssh/table-tennis-backup.pub
   ```

4. 公開サーバの `~/.ssh/authorized_keys` に次の1行を足す。この鍵では `backups/` の読み取りしかできなくなる。
   `rrsync` は rsync に付属する（`which rrsync` で場所を確認）。

   ```
   command="/usr/bin/rrsync -ro <リポジトリのパス>/backups",restrict ssh-ed25519 AAAA...（手順3の公開鍵）
   ```

5. `scripts/nas-pull-backup.sh` を NAS の `/root/nas-pull-backup.sh` にコピーし、一度手動で実行する。
   初回は接続先の確認に `yes` と答えるため、先に `ssh` でつなぐ（`rrsync` のエラーが出て切れれば正常）。

   ```bash
   sudo ssh -i /root/.ssh/table-tennis-backup <ユーザー>@<公開サーバのIP>
   sudo SRC=<ユーザー>@<公開サーバのIP>:./ DEST=/volume1/table-tennis-backup \
     SSH_KEY=/root/.ssh/table-tennis-backup bash /root/nas-pull-backup.sh
   ```

6. コントロールパネル → タスクスケジューラ → 作成 → 予約タスク → ユーザー指定のスクリプト
   - ユーザー: root、毎日 4:30
   - スクリプト: 手順5の2つ目のコマンドから `sudo` を除いたもの
   - 「異常終了した場合のみ」メールで通知する設定を有効にする（DSM のメール通知設定が必要）
7. SSH を普段使わないなら、手順2の設定を無効に戻す（NAS から接続する側なので、動作に影響しない）。

取得の失敗、ファイルの破損、最新のバックアップが2日以上前の場合に異常終了し、メールが届く。

Btrfs のボリュームなら Snapshot Replication で共有フォルダのスナップショットも有効にすると、
NAS 上で誤って消した場合にも戻せる。

## 3. 復元

新しいサーバなら、先に `.env.prod` を置いて `make prod-deploy VERSION=...` を済ませる。
NAS のバックアップを使う場合は、日時のフォルダごと公開サーバの `backups/` にコピーする。

```bash
./scripts/restore-prod.sh backups/<日時>
```

- 確認に `yes` と答えると、サイトを一時停止して復元し、再開する。
- 復元前の状態は `backups/before-restore/` に残る（自動では消えない）。

運用を始めたら、一度は復元を試しておく。
