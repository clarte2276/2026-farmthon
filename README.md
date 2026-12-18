# 플랜에이블 (2026 FARMing-thon)

**온토리**는 장애인 당사자가 활동 목표와 예산에 맞는 복지서비스·보조기기를 찾아 개인예산 모의 이용계획을 작성하는 모바일 웹앱입니다. 상담사는 공유받은 분석 보고서에서 이용자의 목표와 선택 내역을 살펴보고 후속 상담에 활용할 수 있습니다. 실제 수급 자격 확인과 신청은 해당 기관에서 진행합니다.

## 이용 흐름

1. 거주지역, 장애유형, 바우처와 희망 예산을 입력합니다.
2. 비전 대화에서 하고 싶은 활동과 참여에 필요한 지원을 정리합니다.
3. 온톨로지 기반으로 추천된 후보의 근거를 확인하고 항목을 선택합니다. 연결된 지역 프로그램의 일정·요금·신청 페이지도 확인할 수 있습니다.
4. 예산을 배분한 세 가지 이용 조합을 비교합니다.
5. 항목이나 횟수를 조정하고 총액과 잔여예산을 확인합니다.
6. 모의 이용계획을 확정하고 이용자용 계획서와 상담사용 분석 보고서를 확인합니다. 두 문서는 브라우저에서 PDF로 저장하거나 읽기 전용 링크로 공유할 수 있습니다.

모바일 화면에는 큰 글씨와 읽어주기 기능이 있습니다.

## 시스템 구성

- **프론트엔드** · React, TypeScript, Vite, Tailwind CSS
- **백엔드** · FastAPI, SQLAlchemy, SQLite
- **추천·검증** · LangGraph가 대화, 온톨로지 조회, 후보 추천·검토, 상담 보고서 생성을 연결합니다. 예산 합계와 활동 횟수 상한은 서버 규칙으로 계산합니다.
- **배포** · Google Cloud Compute Engine VM에서 Nginx가 프론트엔드 빌드 결과를 제공하고 `/api/v1/` 요청을 FastAPI로 전달합니다. Systemd로 서비스 실행과 HTTPS 인증서 갱신을 관리합니다.

## 로컬 실행

저장소 루트에서 백엔드를 실행합니다.

**macOS·Linux**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r back/requirements.txt
test -f .env || cp .env.example .env
.venv/bin/python -m uvicorn back.main:app --host 127.0.0.1 --port 8000

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r back/requirements.txt
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
.\.venv\Scripts\python.exe -m uvicorn back.main:app --host 127.0.0.1 --port 8000
```

다른 터미널에서 저장소 루트 기준으로 프론트엔드를 실행한 뒤 [http://localhost:5173](http://localhost:5173)을 엽니다.

```sh
cd front
npm ci
npm run dev
```

유효한 `OPENROUTER_API_KEY` 없이도 로컬 온톨로지와 규칙 기반 로직으로 실행할 수 있습니다. 외부 모델을 사용하려면 `.env`에 실제 키를 설정합니다. `PLANABLE_LOCAL_AGENT_ONLY=true`를 설정하면 키가 있어도 로컬 로직을 사용합니다. LangSmith 추적은 기본적으로 꺼져 있으며, 활성화하면 대화나 프로필 정보가 외부로 전송될 수 있습니다.

## 공유와 데이터 보관

- 상담사용 분석 보고서가 준비되면 공유 링크에서 이용자용 계획서와 상담사용 보고서를 함께 열람할 수 있습니다. 상담사용 보고서에는 이용자 정보와 대화 분석이 포함되며, 링크를 받은 사람은 문서를 열람할 수 있습니다.
- 계획을 다시 확정하면 새 링크가 발급됩니다. 기존 링크에는 공유 당시 내용이 남으며, 작성 세션과 공유 링크는 최초 작성일부터 최대 30일 동안 유효합니다.

## 검증과 운영

- **백엔드·에이전트** · 저장소 루트에서 가상환경의 Python으로 `python -m pytest -q`를 실행합니다. 테스트는 인메모리 SQLite를 사용하고 외부 LLM을 호출하지 않습니다.
- **프론트엔드** · `front` 폴더에서 `npm run build`를 실행합니다. `npm run preview`로 빌드 결과를 로컬에서 확인할 수 있습니다.
- **운영 서버** · 배포가 설정된 VM에서 `./server.sh`로 서버 관리 메뉴를 엽니다. `./server.sh deploy`는 검증과 빌드 후 작업 폴더의 코드를 반영합니다. `./server.sh restart`는 배포된 버전을 다시 실행합니다.

최초 설치, SSH 터널, 공개 HTTPS와 OpenRouter 설정은 [배포 가이드](deploy/README.md)를 참고하세요.
