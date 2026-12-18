# 플랜에이블 배포 (Debian 13 / Python 3.13)

이 구성은 기본적으로 **SSH 터널을 통해서만** 시연 앱을 제공합니다. Nginx는 `127.0.0.1:8080`, FastAPI는 `127.0.0.1:8000`에서 실행하며, Vite 개발 서버는 배포하지 않습니다. 브라우저와 터널 사이의 HTTP는 접속자 PC의 루프백에서만 사용되고, 서버까지는 SSH로 암호화됩니다.

## 접속

공개 HTTPS 시연은 아이디·비밀번호 없이 주소만 열면 됩니다. 작성 중인 계획은 브라우저 세션 쿠키로 보호되며, 읽기 전용 공유 링크는 받은 사람이 볼 수 있습니다.

기존 SSH 명령에 `-N -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:127.0.0.1:8080`을 추가하고, 같은 PC에서 <http://localhost:8080>을 엽니다. GCE IAP로 접속하는 경우:

```sh
gcloud compute ssh USER@VM --project=PROJECT --zone=ZONE --tunnel-through-iap -- \
  -N -o ExitOnForwardFailure=yes -L 127.0.0.1:8080:127.0.0.1:8080
```

세션은 작성한 브라우저에 귀속됩니다. 터널 모드에서 복사한 `localhost` 공유 링크는 동일한 터널을 열 수 있는 사람만 사용할 수 있습니다. 시연용 예시 데이터를 사용하고, 운영 앱과 공유 링크에 실제 민감정보를 넣지 마세요.

## 설치된 VM에서 웹 서비스 관리

브라우저 SSH에서 저장소 폴더로 이동한 뒤 **sudo 없이** `./server.sh`를 실행하세요. 메뉴 대신 아래 명령을 직접 써도 됩니다. 필요한 시스템 작업은 명령 안에서 `sudo`로 처리합니다.

| 명령 | 하는 일 |
| --- | --- |
| `./server.sh start` / `./server.sh stop` | 웹 서비스만 켜기 / 끄기. VM과 SSH, 기존 재부팅 자동 시작 설정은 유지합니다. |
| `./server.sh restart` | 이미 배포된 백엔드를 재시작하고 Nginx 설정을 다시 불러옵니다. |
| `./server.sh build` | 테스트와 프론트 빌드만 수행합니다. 운영 사이트는 바뀌지 않습니다. |
| `./server.sh deploy` | 테스트·빌드 후 현재 작업 폴더의 코드를 반영합니다. 설치 후 사이트 검사에 실패하면 기존 앱과 빌드로 복구합니다. |
| `./server.sh status` / `./server.sh logs` | 실행 상태와 배포 버전 / 최근 백엔드 로그를 확인합니다. |

배포 명령은 `/etc/planable/backend.env`와 운영 DB를 덮어쓰지 않습니다. `stop`은 이번 VM의 Nginx가 플랜에이블 전용일 때만 실행됩니다.

## 서비스 최초 설치·수동 업데이트

1. `nginx`, `python3-venv`를 설치합니다. 일반 사용자로 Python 3.13 가상환경에 `pip install --only-binary=:all: -r back/requirements.lock`을 실행하고, `cd front && npm ci --ignore-scripts && npm run build`로 프론트를 빌드합니다.
2. 가상환경을 `/opt/planable/venv`에, `back/`·`agent/`의 Python 소스와 런타임 데이터 `data/final_ontology.ttl`, `data/final_ontology_schema.ttl`, `data/final_policy_chunks.jsonl`을 `/opt/planable/app/`의 같은 상대 경로에 설치합니다. `front/dist/`의 **빌드 결과만** `/var/www/planable/`에 배치합니다. 앱 코드·빌드·가상환경은 root 소유이며 서비스 계정에는 읽기/실행 권한만 부여합니다. 업데이트할 때 `.env`, `.git`, 로컬 DB, 개발 서버 소스를 웹 루트에 복사하지 마세요.
3. `/etc/planable/backend.env`를 root 소유, `0600`으로 생성합니다. 아래 값 중 `SESSION_SIGNING_KEY`는 `openssl rand -hex 32` 출력으로 **최초 한 번** 생성합니다. 키를 바꾸면 기존 편집 세션이 끊깁니다.

   ```ini
   APP_ENV=production
   ALLOWED_HOSTS=localhost,127.0.0.1
   DATABASE_URL=sqlite+aiosqlite:////var/lib/planable/planable.db
   SESSION_SIGNING_KEY=<64자리 이상의 무작위 키>
   OPENROUTER_API_KEY=
   LANGSMITH_TRACING=false
   LANGCHAIN_TRACING_V2=false
   ```

4. `planable.service` → `/etc/systemd/system/planable.service`, `nginx-limits.conf` → `/etc/nginx/conf.d/planable-limits.conf`, `nginx-app.conf` → `/etc/nginx/snippets/planable-app.conf`, `nginx-ssh.conf` → `/etc/nginx/sites-available/planable`로 설치합니다. `sites-enabled/planable` 심볼릭 링크를 활성화하고 새로 설치한 Nginx의 초기 `default` 사이트는 끕니다. 기존 서비스가 있다면 해당 설정이나 포트를 덮어쓰지 마세요.
5. `sudo nginx -t`, `sudo systemctl daemon-reload`, `sudo systemctl enable --now planable nginx`를 실행합니다. 파일을 갱신했다면 `sudo systemctl restart planable` 및 `sudo systemctl reload nginx`를 실행합니다. `curl -fsS -H 'Host: localhost' http://127.0.0.1:8000/health`와 `curl -fsS http://localhost:8080/`로 확인합니다. 헬스체크와 디버그 문서는 프록시 외부에서 제공하지 않습니다.

서비스는 비특권 사용자로 한 프로세스만 실행하며, 기본 `PLANABLE_LOCAL_AGENT_ONLY=true`는 키가 있어도 외부 모델을 호출하지 않습니다. 키가 필요한 운영 설정은 `/etc/planable/backend.env`(root `0600`)에만 보관합니다. SQLite는 `/var/lib/planable`의 비공개 상태 디렉터리에 있고, 앱 데이터는 작성 시작부터 최대 30일 보관합니다. 만료된 데이터는 시작 시와 매 시간 정리합니다. 백업을 도입한다면 접근권한·암호화·보관 기간을 별도로 정해야 합니다.

### 공개 시연에서 OpenRouter를 켤 때

- 방문자 누구나 모델을 호출할 수 있으므로 API 비용이 발생할 수 있습니다. 대화와 계획 데이터 중 필요한 일부가 외부 모델에 전송되므로 실제 개인정보 대신 예시를 사용합니다.
- `nginx-openrouter.conf`를 `/etc/nginx/conf.d/planable-openrouter.conf`에 설치합니다. FastAPI의 외부 네트워크 제한은 그대로 유지합니다. 로컬 `127.0.0.1:8091` 릴레이는 고정된 OpenRouter 채팅 엔드포인트에만 인증서 검증을 거쳐 전송합니다. `8091`을 방화벽에 추가하지 않습니다.
- `/etc/planable/backend.env`에서 `PLANABLE_LOCAL_AGENT_ONLY=false`, `OPENROUTER_BASE_URL=http://127.0.0.1:8091/api/v1`, `OPENROUTER_MODEL=openai/gpt-6.2-sol`, `OPENROUTER_REASONING_MODEL=openai/gpt-6.2-sol`, 실제 `OPENROUTER_API_KEY`, `OPENROUTER_REQUIRE_ZDR=true`를 설정합니다. LangSmith 추적은 끈 상태로 유지하세요.
- 해커톤 배포는 `AGENT_RATE_LIMIT_PER_MIN=0`이며 `OPENROUTER_DAILY_CALL_LIMIT`과 `OPENROUTER_QUOTA_PATH`를 설정하지 않아 서버의 분당·일일 호출 횟수 제한이 없습니다. OpenRouter 계정과 공급자 한도는 따로 적용됩니다. 요청 크기·동시 연결 등의 서버 보호는 유지합니다.
- `nginx -t` 및 서비스 재시작 후 예시 대화에서 AI 응답에 `AI 추천` 배지가 표시되는지 확인합니다. 규칙 기반 응답에는 배지가 표시되지 않습니다.

## 공개 HTTPS로 전환할 때

### GCP 콘솔 (관리자)

1. **Compute Engine → VM 인스턴스 → 대상 VM → 수정(Edit)** 에서 다른 네트워크 태그는 유지하고 `planable-web` 태그를 추가해 저장합니다. 해당 태그를 다른 VM에는 추가하지 않습니다.
2. [Firewall policies](https://console.cloud.google.com/net-security/firewall-manager/firewall-policies/list) → **Create firewall rule**에서 대상 VM의 VPC를 선택합니다. `allow-planable-web`, **Ingress / Allow**, 우선순위 `1000`, **Specified target tags** `planable-web`, **IPv4 ranges** `0.0.0.0/0`, **Specified protocols and ports** `tcp:80,443`으로 생성합니다. `8000`·`8080`·`8091`과 기타 내부 포트는 열지 않습니다. `0.0.0.0/0`은 HTTPS 연결을 누구에게나 허용합니다. 팀에 고정 공인 IP가 있다면 80은 인증 검증용으로 별도 허용하고 443은 팀 IP 대역으로 제한할 수 있습니다.

### 발급·갱신 (VM)

공인 IP 자체를 [Let's Encrypt](https://letsencrypt.org/docs/profiles/#shortlived) 단기 인증서의 이름으로 쓸 수 있으므로 도메인은 필수가 아닙니다. IP가 바뀌면 URL과 인증서 설정을 갱신해야 합니다. 주소를 유지하려면 GCP **IP addresses → External IP addresses → 현재 IP 메뉴 → Promote to static IP address**를 검토하세요. 도메인을 사거나 보유 도메인을 연결할 경우 DNS `A` 레코드를 해당 공인 IPv4로 설정하고, 같은 이름으로 `certbot certonly --webroot -w /var/lib/planable-acme -d HOSTNAME`을 실행한 인증서로 전환합니다. 해당 이름을 `ALLOWED_HOSTS`와 Nginx 템플릿에도 반영해야 합니다.

- 초기 상태는 `nginx-acme.conf`의 `@HOST@`를 공인 IP로 바꾼 검증 전용 vhost입니다. `/.well-known/acme-challenge/` 이외의 요청은 404입니다. `/etc/nginx/sites-enabled/planable-public`에서 `/etc/nginx/sites-available/planable-public-acme`로 연결합니다. 웹루트는 `/var/lib/planable-acme`이며 FastAPI `ALLOWED_HOSTS`에 공인 IP를 추가합니다.
- IP 발급에 필요한 최신 Certbot은 `/opt/planable-certbot/bin/certbot`에 설치합니다. `/etc/planable/public-https.env`에는 `PUBLIC_IPV4=현재_공인_IP`, `/etc/planable/nginx-https.conf.example`에는 같은 이름의 배포 템플릿을 둡니다. `planable-public-https.sh`는 `/usr/local/libexec/planable-public-https`에, `planable-public-https.service` 및 `planable-cert-renew.{service,timer}`는 `/etc/systemd/system/`에 설치합니다.
- 인그레스 규칙을 만든 뒤 VM의 **브라우저 SSH에서 관리자만** 아래를 실행합니다. 검증용 CA → 실제 인증서 발급 → 신뢰 체인·IP 확인 → Nginx 검증·리로드 순서로 동작하고, 실패하면 평문으로 앱을 공개하지 않습니다. 팀원은 설정 후 HTTPS 주소만 열면 됩니다.

  ```sh
  sudo systemctl start planable-public-https.service
  sudo journalctl -u planable-public-https.service -n 30 --no-pager
  ```

- `sudo systemctl enable --now planable-cert-renew.timer`로 자동 갱신을 활성화합니다. IP 인증서는 수명이 짧아 하루 두 번 확인하며 갱신 시 검증 후 Nginx를 다시 읽습니다. 실제 발급 후 `sudo /opt/planable-certbot/bin/certbot renew --dry-run --no-random-sleep-on-renew`로 갱신 경로를 확인하고 실패를 모니터링하세요. **VM 외부 네트워크**에서 인증서 경고 없는 HTTPS 화면, HTTP→HTTPS 전환, API·SSE를 확인한 뒤 URL을 공유합니다.
