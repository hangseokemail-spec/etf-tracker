#!/usr/bin/env bash
# 액티브 ETF 트래커 — 한국 서버 수집기 설치(한 번만).
# 서버 터미널에서:  curl -fsSL https://raw.githubusercontent.com/hangseokemail-spec/etf-tracker/main/server/install.sh | bash
# 하는 일: ~/etf-collector 에 수집기를 두고, 깃허브 토큰을 받아 이 서버에만 저장(chmod 600),
#          10분마다 도는 예약(cron, 없으면 systemd 타이머)을 걸고, 홈페이지에 닿는지 시험한다.
set -euo pipefail
USER="${USER:-$(id -un)}"
DIR="$HOME/etf-collector"
RAW="https://raw.githubusercontent.com/hangseokemail-spec/etf-tracker/main"
REPO="hangseokemail-spec/etf-tracker"
say() { printf '\n▶ %s\n' "$*"; }

say "1/5 파이썬 준비"
command -v python3 >/dev/null || { (command -v dnf && sudo dnf -y install python3) || (sudo apt-get update && sudo apt-get -y install python3); }
mkdir -p "$DIR"
if [ ! -x "$DIR/venv/bin/python" ]; then
  python3 -m venv "$DIR/venv" 2>/dev/null || { (command -v apt-get >/dev/null && sudo apt-get -y install python3-venv) ; python3 -m venv "$DIR/venv"; }
fi
"$DIR/venv/bin/pip" install --quiet --upgrade pip >/dev/null 2>&1 || true
"$DIR/venv/bin/pip" install --quiet cryptography xlrd

say "2/5 수집기 받기"
cat > "$DIR/run.sh" <<EOF
#!/usr/bin/env bash
# 10분마다 불림: 저장소의 최신 코드를 받고(실패하면 있던 것 그대로) 수집기를 돌린다.
cd "$DIR"
for f in server/kr_collect.py pipeline/sources.py pipeline/registry.py pipeline/inbox_pub.pem; do
  curl -fsSL --max-time 30 "$RAW/\$f" -o ".new_\$(basename \$f)" && mv ".new_\$(basename \$f)" "\$(basename \$f)" || rm -f ".new_\$(basename \$f)"
done
# 앞 회차가 아직 돌고 있으면 이번 회차는 건너뜀
if command -v flock >/dev/null 2>&1; then exec flock -n "$DIR/.lock" "$DIR/venv/bin/python" "$DIR/kr_collect.py" "\$@"; fi
exec "$DIR/venv/bin/python" "$DIR/kr_collect.py" "\$@"
EOF
chmod +x "$DIR/run.sh"
for f in server/kr_collect.py pipeline/sources.py pipeline/registry.py pipeline/inbox_pub.pem; do
  curl -fsSL "$RAW/$f" -o "$DIR/$(basename "$f")"
done

say "3/5 깃허브 토큰 (화면에 안 보여요. 붙여 넣고 Enter)"
if [ -s "$DIR/token" ] && [ "${NEW_TOKEN:-}" != "1" ]; then
  echo "이미 저장된 토큰이 있어요(바꾸려면 NEW_TOKEN=1 을 앞에 붙여 다시 실행)."
else
  read -rsp "토큰: " TOK < /dev/tty; echo
  umask 077; printf '%s' "$TOK" > "$DIR/token"; unset TOK
fi
chmod 600 "$DIR/token"
CODE=$(curl -s -o "$DIR/.repo.json" -w '%{http_code}' -H "Authorization: Bearer $(cat "$DIR/token")" "https://api.github.com/repos/$REPO")
if [ "$CODE" != "200" ]; then echo "✗ 토큰으로 저장소를 못 열었어요(HTTP $CODE). 토큰을 다시 확인해 주세요."; exit 1; fi
"$DIR/venv/bin/python" - "$DIR/.repo.json" <<'PY'
import json, sys
p = json.load(open(sys.argv[1])).get('permissions') or {}
print('✓ 토큰 확인: 저장소 쓰기', '가능' if p.get('push') else '확인 안 됨(첫 실행 때 다시 봐요)')
PY
rm -f "$DIR/.repo.json"

say "4/5 10분마다 도는 예약"
if command -v crontab >/dev/null 2>&1; then
  ( crontab -l 2>/dev/null | grep -v 'etf-collector/run.sh' ; echo "*/10 * * * * $DIR/run.sh >/dev/null 2>&1" ) | crontab -
  echo "✓ cron 예약 완료"
else
  sudo tee /etc/systemd/system/etf-collector.service >/dev/null <<EOF
[Unit]
Description=ETF tracker KR collector
[Service]
Type=oneshot
User=$USER
ExecStart=$DIR/run.sh
EOF
  sudo tee /etc/systemd/system/etf-collector.timer >/dev/null <<EOF
[Unit]
Description=ETF tracker KR collector every 10 min
[Timer]
OnCalendar=*:0/10
Persistent=false
[Install]
WantedBy=timers.target
EOF
  sudo systemctl daemon-reload && sudo systemctl enable --now etf-collector.timer
  echo "✓ systemd 타이머 예약 완료"
fi

say "5/5 시험: 지난 평일 보유를 받아 보기(올리지는 않음)"
D=$("$DIR/venv/bin/python" -c "
import datetime as t; d=t.datetime.now(t.timezone(t.timedelta(hours=9))).date()-t.timedelta(days=1)
while d.weekday()>=5: d-=t.timedelta(days=1)
print(d.isoformat())")
"$DIR/run.sh" --date "$D" --dry || true
echo
echo "끝! 위에 '받음(올리지 않음) N 개'가 보이면 정상이에요. 이 화면 마지막 몇 줄을 Claude에게 알려 주세요."
