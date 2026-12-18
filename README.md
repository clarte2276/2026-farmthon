# 플랜에이블 (2026 Farmthon)

장애인 개인예산 모의계획을 위한 6단계 모바일 웹앱입니다. 바우처·예산 계산, 비전 대화, 온톨로지 기반 후보 추천, 조합 비교·조정, 확정 및 공유를 지원합니다. 실제 수급 자격 판정이나 신청 서비스는 아닙니다.

## 로컬 실행

프로젝트 루트에서:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r back/requirements.txt
cp -n .env.example .env
.venv/bin/python -m uvicorn back.main:app --host 127.0.0.1 --port 8000
```

다른 터미널에서:

```sh
cd front
npm ci
npm run dev
```

`http://localhost:5173`에서 사용합니다. OpenRouter 키가 없으면 로컬 온톨로지와 규칙 기반 대체 로직으로 동작합니다. LangSmith는 실제 키와 추적 설정이 모두 있을 때만 사용하세요. 실제 이용자의 대화·프로필을 다룰 때는 외부 추적 전송 여부를 먼저 결정해야 합니다.

## 운영 서버 조작

이미 배포가 설정된 VM에서 저장소 루트의 `./server.sh`를 실행하면 켜기·끄기·재시작·빌드·배포 메뉴가 열립니다. 코드 변경을 운영에 반영하려면 `./server.sh deploy`를 사용하세요. `restart`는 이미 배포된 버전만 다시 실행합니다.

## 검증·배포

- 백엔드·에이전트: `.venv/bin/python -m pytest -q` (별도 인메모리 SQLite, 외부 LLM 호출 없음).
- 프론트엔드: `cd front && npm run build`. `npm run preview`로 빌드 결과를 로컬에서 확인할 수 있습니다.
- 운영 배포와 공개 HTTPS·OpenRouter 설정은 [배포 가이드](deploy/README.md)를 참고하세요. 운영 환경은 Nginx로 빌드 결과를 서빙하고, 같은 출처의 `/api/v1/*`만 FastAPI로 전달합니다.
- 작성 세션은 브라우저의 서명된 세션 쿠키로 보호됩니다. 개별 사용자 계정·기기 간 복구는 지원하지 않습니다. 읽기 전용 공유 링크에는 계획 항목·금액만 포함되며, 다시 확정하면 기존 링크를 덮어쓰지 않고 새 링크를 발급합니다. 세션과 링크는 작성 시작부터 최대 30일 뒤 만료됩니다. 실제 개인정보 대신 예시 정보를 사용하세요.
