#!/usr/bin/env bash
# farmthon-server: control the existing Planable services, not the VM itself.
set -Eeuo pipefail
ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$ROOT"
BACKEND=planable.service
PROXY=nginx.service
RENEW=planable-cert-renew.timer

usage() {
    printf '%s\n' '사용법: ./server.sh [start|stop|restart|status|build|deploy|logs]' \
        '  start    서버 켜기' '  stop     서버 끄기 (VM과 SSH는 유지)' \
        '  restart  이미 배포된 버전을 다시 실행' '  status   서비스 상태와 배포 버전 확인' \
        '  build    테스트 및 프론트 빌드 (운영 반영 없음)' \
        '  deploy   테스트·빌드 후 현재 작업 폴더의 코드를 운영에 반영' \
        '  logs     최근 백엔드 로그 확인'
}

fail() { printf '%s\n' "$*" >&2; exit 1; }

public_host() {
    local domain ip
    domain=$(sudo awk -F= '$1 == "PUBLIC_DOMAIN" {print $2}' /etc/planable/public-https.env)
    if [[ $domain =~ ^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$ ]]; then
        printf '%s' "$domain"
        return
    fi
    ip=$(sudo awk -F= '$1 == "PUBLIC_IPV4" {print $2}' /etc/planable/public-https.env)
    [[ $ip =~ ^[0-9]+(\.[0-9]+){3}$ ]] || fail '공개 도메인 또는 IP 설정을 확인해 주세요: /etc/planable/public-https.env'
    printf '%s' "$ip"
}

require_deployment() {
    [[ -x /opt/planable/venv/bin/python && -d /opt/planable/app && -f /var/www/planable/index.html ]] ||
        fail '기존 Planable 배포를 찾을 수 없습니다. 이 명령은 배포가 설정된 VM에서만 실행하세요.'
}

wait_backend() {
    local i
    for i in {1..30}; do
        if curl --noproxy '*' -fsS --max-time 2 -H 'Host: localhost' http://127.0.0.1:8000/health >/dev/null 2>&1; then
            return
        fi
        sleep 1
    done
    fail '백엔드가 아직 응답하지 않습니다. ./server.sh logs 로 확인하세요.'
}

status() {
    local unit state revision
    for unit in "$PROXY" "$BACKEND" "$RENEW"; do
        state=$(systemctl is-active "$unit" || true)
        printf '%-28s %s\n' "$unit" "${state:-unknown}"
    done
    if [[ -r /opt/planable/app/.release ]]; then
        IFS= read -r revision < /opt/planable/app/.release || true
        printf '배포 버전: %s\n' "$revision"
    fi
}

start() {
    local host
    host=$(public_host)
    sudo nginx -t
    if [[ ${1:-} == restart ]]; then
        sudo systemctl start "$PROXY"
        sudo systemctl restart "$BACKEND"
        sudo systemctl reload "$PROXY"
    else
        sudo systemctl start "$PROXY" "$BACKEND"
    fi
    sudo systemctl start "$RENEW"
    wait_backend
    # A certificate can expire while nginx was stopped for several days.
    if ! sudo openssl x509 -checkend 0 -noout -in "/etc/letsencrypt/live/$host/cert.pem" >/dev/null; then
        sudo systemctl start planable-cert-renew.service
    fi
    curl --noproxy '*' -fsS --max-time 8 --connect-to "$host:443:127.0.0.1:443" "https://$host/" -o /dev/null
    printf '서버가 실행 중입니다: https://%s/\n' "$host"
}

stop() {
    # Nginx is dedicated to Planable on this VM. Refuse if new sites were added.
    sudo bash -s <<'CHECK'
set -eu
for conf in /etc/nginx/sites-enabled/* /etc/nginx/conf.d/*.conf; do
    [ -e "$conf" ] || continue
    case "$conf" in
        /etc/nginx/sites-enabled/planable|/etc/nginx/sites-enabled/planable-public|/etc/nginx/conf.d/planable-limits.conf|/etc/nginx/conf.d/planable-openrouter.conf) ;;
        *) printf '다른 Nginx 설정이 있어 중지하지 않았습니다: %s\n' "$conf" >&2; exit 1 ;;
    esac
done
CHECK
    sudo systemctl stop "$RENEW" planable-cert-renew.service "$BACKEND" "$PROXY"
    printf '웹 서비스만 중지했습니다. SSH는 그대로 사용할 수 있으며 재부팅 시 기존 자동 시작 설정이 적용됩니다.\n'
}

build() {
    (( EUID != 0 )) || fail '빌드와 배포는 sudo 없이 ./server.sh 로 실행하세요.'
    if ! command -v node >/dev/null || ! command -v npm >/dev/null; then
        export PATH="$HOME/.local/share/pi-node/current/bin:$PATH"
    fi
    command -v node >/dev/null && command -v npm >/dev/null || fail '프론트 빌드에 Node.js와 npm이 필요합니다.'
    if [[ ! -x .venv/bin/python ]]; then python3 -m venv .venv; fi
    .venv/bin/python -m pip --disable-pip-version-check install -q --only-binary=:all: \
        -r back/requirements.lock 'pytest>=8.3' 'pytest-asyncio>=0.24'
    OPENROUTER_API_KEY='' PLANABLE_LOCAL_AGENT_ONLY=true LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false \
        .venv/bin/python -m pytest -q
    (cd front && npm ci --ignore-scripts && VITE_API_PREFIX='' VITE_APP_TITLE='' npm run build)
    printf '빌드 완료. 운영 반영은 ./server.sh deploy 로 합니다.\n'
}

runtime_matches_lock() {
    /opt/planable/venv/bin/python - "$ROOT/back/requirements.lock" <<'PY'
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys
for line in Path(sys.argv[1]).read_text().splitlines():
    name, sep, wanted = line.partition("==")
    if not sep or line.lstrip().startswith("#"):
        continue
    try:
        if version(name.strip()) != wanted.strip():
            sys.exit(1)
    except PackageNotFoundError:
        sys.exit(1)
PY
}

install_release() {
    local ip=$1 revision=$2 prepared_venv=$3
    sudo bash -s -- "$ROOT" "$ip" "$revision" "$prepared_venv" <<'INSTALL'
set -Eeuo pipefail
repo=$1 ip=$2 revision=$3 prepared_venv=$4
base=/opt/planable
app=$base/app venv=$base/venv web=/var/www/planable
conf=/etc/nginx/snippets/planable-app.conf
stage=$(mktemp -d "$base/.app-$revision.XXXXXX")
backup=$(mktemp -d "$base/rollback-$revision.XXXXXX")
venv_stage=''
conf_changed=0 app_saved=0 venv_saved=0 page_changed=0 mascot_changed=0 applied=0 restart_started=0
systemctl is-active --quiet nginx.service && was_nginx=1 || was_nginx=0
systemctl is-active --quiet planable.service && was_app=1 || was_app=0
systemctl is-active --quiet planable-cert-renew.timer && was_timer=1 || was_timer=0
cleanup() {
    local rc=$?
    trap - EXIT
    set +e
    if (( ! applied )); then
        printf '배포 실패: 이전 버전으로 복구합니다 (%s).\n' "$backup" >&2
        if (( page_changed )); then
            install -m 0644 "$backup/index.html" "$web/.index-planable-restore"
            mv -fT "$web/.index-planable-restore" "$web/index.html"
        fi
        if (( mascot_changed )); then
            rm -rf -- "$web/ontori"
            if [[ -d "$backup/ontori" ]]; then cp -a "$backup/ontori" "$web/ontori"; fi
        fi
        if (( app_saved )); then
            if [[ -e "$app" ]]; then mv -T "$app" "$backup/rejected-app"; fi
            mv -T "$backup/app" "$app"
        fi
        if (( venv_saved )); then
            if [[ -e "$venv" ]]; then mv -T "$venv" "$backup/rejected-venv"; fi
            mv -T "$backup/venv" "$venv"
        fi
        if (( conf_changed )); then install -m 0644 "$backup/nginx-app.conf" "$conf"; fi
        if (( restart_started )); then
            if (( was_nginx )); then nginx -t && systemctl reload-or-restart nginx.service; else systemctl stop nginx.service; fi
            if (( was_app )); then systemctl restart planable.service; else systemctl stop planable.service; fi
            if (( ! was_timer )); then systemctl stop planable-cert-renew.timer; fi
        fi
    fi
    rm -rf -- "$stage"
    if [[ -n $venv_stage ]]; then rm -rf -- "$venv_stage"; fi
    rm -f -- "$web/.index-planable-next"
    return "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
cp -a "$conf" "$backup/nginx-app.conf"
cp -a "$web/index.html" "$backup/index.html"
if [[ -d "$web/ontori" ]]; then cp -a "$web/ontori" "$backup/ontori"; fi
chmod 0755 "$stage"
while IFS= read -r -d '' file; do
    install -D -m 0644 "$repo/$file" "$stage/$file"
done < <(cd "$repo" && find agent back -type f -name '*.py' -print0)
for file in final_ontology.ttl final_ontology_schema.ttl final_policy_chunks.jsonl local_programs.jsonl; do
    install -D -m 0644 "$repo/data/$file" "$stage/data/$file"
done
printf '%s\n' "$revision" > "$stage/.release"
chmod 0644 "$stage/.release"
if [[ -n "$prepared_venv" ]]; then
    venv_stage=$(mktemp -d "$base/.venv-$revision.XXXXXX")
    cp -a --no-preserve=ownership "$prepared_venv" "$venv_stage/venv"
fi
install -d -m 0755 "$web/assets" "$web/ontori"
mascot_changed=1
install -m 0644 "$repo"/front/dist/assets/* "$web/assets/"
install -m 0644 "$repo"/front/dist/ontori/*.webp "$web/ontori/"
install -m 0644 "$repo/front/dist/index.html" "$web/.index-planable-next"
conf_changed=1
install -m 0644 "$repo/deploy/nginx-app.conf" "$conf"
nginx -t

mv -T "$app" "$backup/app"
app_saved=1
mv -T "$stage" "$app"
if [[ -n "$prepared_venv" ]]; then
    mv -T "$venv" "$backup/venv"
    venv_saved=1
    mv -T "$venv_stage/venv" "$venv"
fi
restart_started=1
systemctl start nginx.service
systemctl restart planable.service
for i in {1..30}; do
    if curl --noproxy '*' -fsS --max-time 2 -H 'Host: localhost' http://127.0.0.1:8000/health >/dev/null 2>&1; then break; fi
    sleep 1
done
curl --noproxy '*' -fsS --max-time 3 -H 'Host: localhost' http://127.0.0.1:8000/health >/dev/null
systemctl reload nginx.service
if ! openssl x509 -checkend 0 -noout -in "/etc/letsencrypt/live/$ip/cert.pem" >/dev/null; then
    systemctl start planable-cert-renew.service
fi
web_get() { curl --noproxy '*' -fsS --max-time 4 --connect-to "$ip:443:127.0.0.1:443" "https://$ip$1"; }
for i in {1..10}; do
    if web_get /ontori/hi.webp >/dev/null 2>&1; then break; fi
    sleep 1
done
web_get /ontori/hi.webp >/dev/null
web_get /api/v1/meta/vouchers >/dev/null
mv -fT "$web/.index-planable-next" "$web/index.html"
page_changed=1
web_get / | cmp - "$web/index.html"
systemctl start planable-cert-renew.timer
applied=1
printf '배포 완료: %s · https://%s/\n이전 버전 백업: %s\n' "$revision" "$ip" "$backup"
INSTALL
}

deploy() (
    local host revision temp='' candidate=''
    host=$(public_host)
    build
    revision=$(git rev-parse --short HEAD)
    if [[ -n $(git status --short --untracked-files=normal) ]]; then revision+="-worktree"; fi
    if ! runtime_matches_lock; then
        temp=$(mktemp -d)
        trap 'rm -rf -- "$temp"' EXIT
        candidate="$temp/venv"
        python3 -m venv "$candidate"
        "$candidate/bin/python" -m pip --disable-pip-version-check install -q --only-binary=:all: -r back/requirements.lock
        "$candidate/bin/python" -m pip check
    fi
    install_release "$host" "$revision" "$candidate"
)

if [[ $# -eq 0 && -t 0 ]]; then
    printf '1) 서버 켜기\n2) 서버 끄기\n3) 재시작\n4) 상태 확인\n5) 빌드\n6) 운영 배포\n7) 로그\n0) 종료\n'
    IFS= read -r -p '번호: ' choice
    case "$choice" in
        1) set -- start ;;
        2) IFS= read -r -p '웹 서비스를 끌까요? [y/N] ' answer; [[ $answer == [yY] ]] || exit 0; set -- stop ;;
        3) set -- restart ;;
        4) set -- status ;;
        5) set -- build ;;
        6) set -- deploy ;;
        7) set -- logs ;;
        0) exit 0 ;;
        *) fail '메뉴에 있는 번호를 입력하세요.' ;;
    esac
fi
if [[ $# -eq 0 ]]; then usage; exit 0; fi
[[ $# -eq 1 ]] || { usage; exit 1; }
case "$1" in
    -h|--help|help) usage; exit 0 ;;
    status) status; exit 0 ;;
    logs) exec sudo journalctl -u "$BACKEND" -n 40 --no-pager ;;
    build) ;;
    start|stop|restart|deploy) require_deployment; sudo -v ;;
    *) usage; exit 1 ;;
esac
mkdir -p -m 0700 "$HOME/.cache/planable"
exec 9>"$HOME/.cache/planable/server.lock"
flock -n 9 || fail '이미 다른 서버 작업을 실행 중입니다.'
case "$1" in
    start) start ;;
    stop) stop ;;
    restart) start restart ;;
    build) build ;;
    deploy) deploy ;;
esac
