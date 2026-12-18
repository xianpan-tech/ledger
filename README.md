# 个人账本（攒钱还债）

FastAPI + SQLite 单人记账服务。Muse 通过接口记账和查询，手机浏览器打开首页看报表。
设计见 `docs/2026-12-19-ledger-design.md`，Muse 用法见 `skill/ledger/SKILL.md`。

## 本地开发
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/pytest -q
LEDGER_DB=dev.db LEDGER_TOKEN=t .venv/bin/uvicorn ledger.app:app --reload
```

## 部署到亚马逊服务器（Amazon Linux / Ubuntu）

1. **DuckDNS**：在 https://www.duckdns.org 用 GitHub 等账号登录，申请一个子域（如 `myledger`），IP 填服务器的公网 IP。
   - 建议给服务器绑定 **Elastic IP**，否则重启后 IP 会变。
2. **安全组**：入站只开放 22（最好只限你的 IP）、80、443。不要开放 8000。
3. **装代码**：
   ```bash
   sudo useradd -r -m -d /opt/ledger ledger
   sudo -u ledger git clone <你的仓库或 scp 上传> /opt/ledger
   cd /opt/ledger && sudo -u ledger python3 -m venv .venv && sudo -u ledger .venv/bin/pip install -r requirements.txt
   sudo mkdir -p /var/lib/ledger && sudo chown ledger /var/lib/ledger
   ```
4. **密钥和配置** `/etc/ledger.env`（权限 600，属主 ledger）：
   ```
   LEDGER_DB=/var/lib/ledger/ledger.db
   LEDGER_TOKEN=<用 openssl rand -hex 32 生成>
   BACKUP_DIR=/var/backups/ledger
   ```
5. **常驻服务**：
   ```bash
   sudo cp deploy/ledger.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now ledger
   ```
6. **HTTPS**：安装 Caddy，把 `deploy/Caddyfile` 里的 `<子域>` 改掉后放到 `/etc/caddy/Caddyfile`，`sudo systemctl reload caddy`。证书自动申请。
7. **备份**：安装 `sqlite3`，`sudo mkdir -p /var/backups/ledger && sudo chown ledger /var/backups/ledger`，
   `sudo -u ledger crontab -e` 加一行：`0 3 * * * /opt/ledger/deploy/backup.sh`
   （服务器时区是 UTC 的话，这是北京时间 11 点；想北京时间凌晨 3 点就写 `0 19 * * *`）

## 部署后检查
- 手机打开 `https://<子域>.duckdns.org/`，证书有效，输入密钥后能看到看板
- `curl https://<子域>.duckdns.org/tx` 不带密钥 → 401
- 手动执行一次 `sudo -u ledger /opt/ledger/deploy/backup.sh`，`/var/backups/ledger` 下出现当天的备份

## 接入 Muse
把 `skill/ledger/` 放进 Muse 的 skills 目录，在 Muse 里配置环境变量 `LEDGER_URL=https://<子域>.duckdns.org` 和 `LEDGER_TOKEN`。
然后先说一句"帮我录入债务：信用卡A 剩 12000，年利率 18%，每月还 1500，10 号还款"试试（Muse 会按 skill 把 18% 换成 0.18；传成 18 接口会拒绝）。
