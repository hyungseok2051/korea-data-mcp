# korea-data-mcp — 배포 준비 상태와 형석 님이 직접 하실 단계

코드·테스트·배포 설정은 `work/korea-data-mcp/`에 완성되어 있습니다. 외부 계정
가입, 카드 등록, GitHub 공개 푸시는 형석 님 계정으로만 가능해서 손대지 않았습니다.

## 지금 상태

| 항목 | 상태 |
| --- | --- |
| MCP 서버 (Free 4개 + Pro 3개 도구) | 완성, 실데이터 동작 확인 |
| Polar.sh 라이선스 검증 (캐싱 포함) | 완성, 목 서버로 통과/차단/캐시 검증 |
| README(영문)·Dockerfile·smithery.yaml·mcpize.yaml·fly.toml·render.yaml | 완성 |
| 테스트 | 33개 통과 (실데이터 호출, Pro 차단/통과, HTTP 전송 포함) |
| 로컬 git 커밋 | 완료 (`git log`로 확인 가능), 원격 푸시는 안 함 |
| data.go.kr 키 | `.env`의 기존 키로 5개 데이터셋 모두 정상 응답 확인 (추가 신청 불필요) |
| GitHub 푸시 | **불가** — 현재 GitHub 연결 토큰이 무효 상태 (`gh auth status` 실패) |
| Polar.sh 계정/정산 | 안 함 (임의 가입 금지 지시) |
| 유료 호스팅 결제 | 안 함 |

## 형석 님이 하실 단계 (순서대로)

### 1. GitHub 저장소 만들고 푸시

Pickle 앱에서 GitHub를 다시 연결한 뒤 알려주시면 제가 푸시까지 해드릴 수 있습니다.
직접 하시려면:

```bash
cd /workspace/work/korea-data-mcp
git remote add origin https://github.com/hyungseok2051/korea-data-mcp.git
git branch -M main
git push -u origin main
```

공개 저장소로 올라가면 코드와 README가 전 세계에 공개됩니다. `.env`와 API 키는
커밋에서 제외되어 있습니다(키 노출 검사 완료).

### 2. Polar.sh 가입 + $15/월 상품 만들기 (Pro 과금)

1. https://polar.sh 접속 → GitHub 로그인 → Organization 생성
2. Settings → Identifiers 에서 **Organization ID** 복사
3. Products → New product: 이름 `Korea Data MCP Pro`, 가격 **$15/month**, Subscription
4. Benefits → New benefit → **License keys** → Benefit ID 복사 (활성화 한도 5 이상 권장)
5. 체크아웃 링크 복사 → `POLAR_CHECKOUT_URL`
6. Finance → Payouts 에서 **한국 정산 계좌**(은행 또는 Payoneer) 연결.
   개인 판매자는 사업자등록 또는 세무 인터뷰 확인을 요구할 수 있습니다.
7. (선택) 샌드박스로 먼저 시험: `POLAR_API_BASE=https://sandbox-api.polar.sh`

### 3. 호스팅 선택 (하나만 하면 됨)

| 방법 | 비용 | 명령/절차 | 비고 |
| --- | --- | --- | --- |
| **MCPize** | 무료 (1서버, 월 25만 요청) | `npx mcpize login && npx mcpize deploy` | 무료 플랜은 비밀값 1개 → `DATA_GO_KR_API_KEY` 저장, Pro 키는 사용자가 인자로 전달 |
| **Fly.io** | 월 수백 원~ (사용량) | `fly launch --no-deploy` → `fly secrets set DATA_GO_KR_API_KEY=... POLAR_ORGANIZATION_ID=...` → `fly deploy` | 항상 켜둘 수 있음 |
| **Render** | 무료(유휴 시 슬립) | Blueprint로 저장소 연결 → `render.yaml` 자동 인식 | 첫 요청이 몇 초 느림 |
| **Smithery** | 무료 | smithery.ai 로그인 → Add Server → 저장소 선택 → 키 입력 → 배포 | MCP 레지스트리 노출 효과 큼 (GitHub 푸시 선행) |

### 4. 배포 후 확인

```bash
# HTTP 엔드포인트 (MCPize/Render/Fly 공통)
curl -s https://<배포주소>/mcp -H 'Accept: application/json' -H 'Content-Type: application/json' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

- 무료 도구 4개가 실데이터를 주는지
- Pro 도구를 키 없이 부르면 업그레이드 안내가 오는지
- Polar에서 테스트 라이선스를 산 뒤 그 키로 `korea_data_bulk_export`가 데이터를 주는지

### 5. (선택) 가격·문구 다듬기

- `POLAR_CHECKOUT_URL`이 `https://polar.sh/YOUR-STORE/korea-data-mcp` 그대로면
  업그레이드 안내에 그 주소가 나옵니다. 상품 만든 뒤 실제 링크로 바꿔 주세요.

## 참고: 운영 시 주의

- data.go.kr 무료 쿼터는 하루 수천 건 수준입니다. 캐시(차트 5분, 공고 10분,
  실거래 15분, 관광 15분)로 호출량을 줄여 두었습니다.
- 서버는 읽기 전용이며 주민등록·개인정보 데이터는 다루지 않습니다.
- Pro 라이선스 검증은 10분 캐시라서, 사용자가 구독을 취소해도 최대 10분간은
  통과할 수 있습니다(일반적인 트레이드오프).

---

## 2026-12-08 09:20 — Smithery 종료 확인, MCPize 무료 배포 완료

**Smithery는 더 이상 새 서버를 받지 않습니다.** 2026-10-31에 계정·API 키·CLI·
프록시(server.smithery.ai)를 종료했고, smithery.ai는 Arcade가 운영하는 검증된
서버 큐레이션 디렉터리만 남았습니다(제출 경로 없음). 근거:
https://www.smithery.ai/future

### 배포된 것 (MCPize 무료 플랜)

| 항목 | 값 |
| --- | --- |
| MCP 엔드포인트 | https://korea-data-mcp.mcpize.run |
| 마켓플레이스 페이지 | https://mcpize.com/mcp/korea-data-mcp |
| Playground | https://mcpize.com/mcp/korea-data-mcp/playground |
| 레지스트리 | https://korea-data-mcp.mcpize.run/api/v1/tools/<tool> (Bearer: MCPize API 키) |
| 리전/런타임 | US (Oregon), Docker 빌드, 7개 도구 자동 인식 |
| 공개 상태 | active · marketplace 전체 공개 |

검증(2026-12-08 09:17 KST):
- `korea_kpop_top_charts` 실데이터 응답 (1위 아일릿 「체포하겠어」)
- `korea_data_bulk_export` Pro 게이팅 문구 정상

### 남은 문제 (원인: GitHub 푸시 불가 403)

1. `DATA_GO_KR_API_KEY`가 컨테이너에 전달되지 않아 공고/실거래/관광 3개 무료
   도구가 "키 없음" 안내만 반환. MCPize 무료 플랜은 서비스 변수 1개만 허용하고,
   저장소의 `mcpize.yaml`에 `secrets:` 선언이 없어 주입이 안 되는 것으로 보임
   (대시보드의 Redeploy 버튼은 오류로 동작하지 않음).
2. `POLAR_ORGANIZATION_ID` / `POLAR_CHECKOUT_URL`이 없어 Pro 검증 불가 +
   업그레이드 링크가 `https://polar.sh/YOUR-STORE/korea-data-mcp` 자리표시자로 노출.

두 문제 모두 로컬 커밋 `237cb48`(Dockerfile ENV 기본값 + mcpize.yaml container/
secrets 선언 + 테스트 수정)을 GitHub main에 푸시하면 해결됩니다. 현재 푸시는
`403 Permission denied`로 막혀 있습니다(Pickle GitHub 코드 쓰기 권한 꺼짐).
