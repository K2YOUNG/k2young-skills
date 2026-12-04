# paper-similarity-graph 단계별 안내

설치부터 첫 논문 지도를 만들기까지 순서대로 정리한 안내입니다. 단계마다 실행할 명령과 확인할 결과를 적었습니다. 이 안내를 대신 따라 하는 코딩 에이전트는 명령을 직접 실행하되, **(직접)** 표시가 있는 단계에서는 멈추고 사람에게 넘기세요.

## 이 플러그인이 하는 일

논문 한 편(arXiv 링크, DOI, 제목)을 주면 그 논문과 **비슷한** 논문들을 [Connected Papers](https://www.connectedpapers.com)처럼 한 장의 지도로 그려 줍니다. 결과물은 브라우저에서 바로 열리는 HTML 파일 하나입니다.

여기서 "비슷하다"는 "인용한다"와 다릅니다. 두 논문을 나중 논문들이 함께 인용하거나(공동 인용), 두 논문이 같은 선행 논문을 인용하면(서지 결합) 가깝다고 봅니다. 그래서 시드 논문을 인용하지 않은 가까운 논문도 지도에 나옵니다. 여기에 작은 모델(Claude Haiku)이 후보 논문의 본문을 직접 읽고 시드와 얼마나 가까운지 점수를 매기며, 두 점수를 섞어 최종 순위를 정합니다.

## 1. 준비물 확인

```sh
claude --version      # Claude Code (로그인 상태)
python3 --version     # 3.8 이상
pdftotext -v          # 선택: PDF로만 있는 논문을 읽을 때 사용
```

- `claude` 명령이 `PATH`에 있어야 합니다. 스킬이 이 명령으로 본인의 Claude Code 로그인을 써서 Haiku를 부르므로, Anthropic API 키는 필요 없습니다. `claude`가 없어도 지도는 만들어지지만 인용 유사도만 씁니다.
- `pdftotext`는 poppler에 들어 있습니다(macOS는 `brew install poppler`, Debian/Ubuntu는 `sudo apt install poppler-utils`). **(직접)** 필요하면 설치하세요. 없으면 PDF로만 있는 논문은 초록으로 읽습니다.

## 2. 플러그인 설치

```sh
claude plugin marketplace add K2YOUNG/paper-similarity-graph-plugin
claude plugin install paper-similarity-graph@paper-similarity-graph
```

**(직접)** Claude Code를 다시 시작해야 스킬이 로드됩니다.

## 3. 무료 API 키 등록 (권장)

키가 하나도 없어도 동작하지만, OpenAlex 키가 있으면 훨씬 안정적입니다. 모든 키는 무료입니다.

| 키 | 발급처 | 효과 |
|---|---|---|
| `OPENALEX_API_KEY` | https://openalex.org (가입 후 설정 메뉴) | **권장.** 키가 없으면 같은 네트워크의 모든 사용자가 하루 약 1,000회를 나눠 씁니다. 키가 있으면 본인만 하루 약 10,000회. 첫 빌드에 30~45회 정도 씁니다. |
| `S2_API_KEY` | https://www.semanticscholar.org/product/api | OpenAlex 데이터가 부족한 곳(아주 최신 논문, 참고문헌 목록 누락)을 Semantic Scholar로 채웁니다. 키가 없으면 대부분 요청 제한에 걸려 건너뜁니다. |
| `CORE_API_KEY` | https://core.ac.uk/services/api | arXiv에 없는 논문의 본문을 대학 리포지터리에서 가져옵니다. |
| `ELSEVIER_API_KEY` | https://dev.elsevier.com | Elsevier 논문의 초록을 가져옵니다. 본문은 구독 기관의 교내망에서만 받을 수 있습니다. 공학 계열에서 쓸모가 있고, AI/CS 분야에는 필요 없습니다. |

**(직접)** 키는 본인만 읽을 수 있는 파일에 저장합니다. 편집기로 `~/.config/simgraph/keys`를 열고(폴더가 없으면 만듭니다) 키마다 한 줄씩 적습니다.

```sh
export OPENALEX_API_KEY=발급받은-키
export S2_API_KEY=발급받은-키
```

그다음 파일 권한을 본인만 읽게 바꿉니다.

```sh
chmod 600 ~/.config/simgraph/keys
```

같은 이름의 환경 변수를 써도 되며, 환경 변수가 파일보다 우선합니다. Claude 대화창에 키를 붙여 넣지 마세요. 스킬은 키를 묻지도, 화면에 출력하지도 않습니다.

## 4. 첫 지도 만들기

Claude Code에서 평소 말투로 요청하면 됩니다.

- "https://arxiv.org/abs/2406.09246 로 connected papers 그래프 만들어 줘"
- "이 논문 주변 연구 지형을 지도로 그려 줘: https://doi.org/10.1038/s41586-021-03819-2"
- "*Code as Policies*와 비슷한 논문 30편만. 로봇 제어용 코드 생성 위주로, 범용 VLA 모델은 빼고"

진행 순서는 다음과 같습니다.

1. **빌드** (처음에는 4~7분). 스크립트가 시드 논문을 찾고, 시드를 인용한 논문과 시드가 인용한 논문을 모아 인용 유사도를 계산합니다. 이어서 Haiku가 후보 100편 정도를 읽고 시드와 얼마나 가까운지 점수를 매깁니다. 0.4점(같은 연구 분야) 이상인 논문은 모두 지도에 들어가며, 정해진 개수는 없습니다.
2. **클러스터 이름 짓기.** Claude가 요약표 하나를 읽고 묶음마다 이름을 붙이고, 시드의 배경과 이후 흐름을 두 줄로 정리하고, 읽을 순서를 고릅니다.
3. **렌더링.** 스크립트가 `similarity-map.html`을 만듭니다. 사용 중인 Claude 클라이언트가 아티팩트 게시를 지원하면 링크를 받고, 아니면 파일 경로를 받습니다. 어느 브라우저에서나 열립니다.

마지막에 Claude가 짧게 보고합니다. 클러스터 목록, 시드를 인용하지 않는데도 가까운 논문 두세 편(인용 트리로는 놓치는 논문), 본문까지 읽은 비율, 모델 비용이 들어갑니다.

## 5. 지도 조정하기

요청 문장에 넣거나 옵션으로 넘깁니다.

| 이렇게 요청 | 옵션 | 효과 |
|---|---|---|
| "30편만" | `--size 30` | 지도 크기에 상한을 둡니다. 기본값은 상한 없음입니다. 모델이 읽고 시드와 0.4점(같은 연구 분야) 이상을 준 논문은 모두 넣으므로, 분야가 넓을수록 지도도 커집니다. |
| "코드 생성 위주로" | `--focus "code generation"` | 이 단어 쪽으로 순위를 다시 매깁니다. 긍정 표현만 쓰세요. |
| "범용 VLA는 빼고" | `--exclude "VLA, vision-language-action"` | 제목에 해당 문구가 있는 후보를 뺍니다. 빠진 만큼 다른 논문으로 채웁니다. |
| "가능한 한 많이" | `--read 300` | 모델이 더 많은 후보를 읽어서 기준을 통과할 기회를 늘립니다. 비용과 시간이 더 듭니다(몇 달러, 15~25분). |
| "가장 가까운 논문만" | `--min-text 0.7` | 같은 문제를 다루는 논문만 남깁니다. |
| "빠르게, 모델 없이" | `--no-read` | 인용 유사도만 사용. 30~90초, 모델 비용 없음. |
| 본문 유사도 비중 높이기 | `--text-weight 0.7` | 최종 점수에서 모델 점수가 차지하는 비중 (기본 0.5). |
| 나온 지 얼마 안 된 논문 | `--s2 merge` | OpenAlex가 부족한 곳만이 아니라 모든 단계에서 Semantic Scholar를 함께 씁니다. |
| 인용이 아주 많은 논문 | `--citers 1000` | 인용 논문을 더 많이 표본으로 뽑습니다 (OpenAlex 키 필요). |

이미 받은 데이터는 모두 캐시에 남으므로, 옵션을 바꿔 다시 만들어도 금방 끝납니다.

## 6. 지도 읽는 법

- **그래프.** 가까이 붙어 있고 선으로 이어진 논문끼리 비슷합니다. 선이 있다고 해서 한쪽이 다른 쪽을 인용했다는 뜻은 아닙니다. 원 크기는 인용 수, 색은 출판 연도(또는 클러스터)입니다. 마우스를 올리면 이웃 논문이 강조되고, 끌어서 옮기거나 스크롤로 확대할 수 있습니다.
- **왼쪽 패널.** Guide(흐름 요약, 클러스터, 읽는 순서), Papers, Prior(기반 연구), Derivative(후속 연구, 서베이), Saved, About(방법과 데이터 범위). 목록은 정렬할 수 있고, 검색어·연도·"인용 관계 없음"·"PDF 있음"으로 거를 수 있습니다.
- **논문 클릭.** "Why similar"에 모델이 판단한 이유와 점수, 그리고 본문·초록·제목 중 무엇을 읽었는지가 나옵니다. 아래에 논문 카드, 초록, 링크, 가장 가까운 논문, 저장, BibTeX 복사가 있습니다. "Graph for this paper"를 누르면 그 논문으로 새 지도를 만드는 요청 문장이 복사되니, Claude에 붙여 넣으면 됩니다.
- **Export**(오른쪽 위): 전체 또는 저장한 논문의 BibTeX, CSV, SVG 이미지.

## 7. 스킬 없이 스크립트만 쓰기 (선택)

```sh
SG=$(ls -d ~/.claude/plugins/cache/paper-similarity-graph/*/*/skills/paper-similarity-graph/scripts/simgraph.py | tail -1)
python3 "$SG" build 2406.09246 --out ./simgraph-openvla
python3 "$SG" render ./simgraph-openvla
```

Claude가 쓰는 `clusters.txt`가 없으면 클러스터 이름 없이 그려집니다. 전체 옵션은 `python3 "$SG" build -h`로 확인하세요.

## 문제 해결

| 이런 메시지가 보이면 | 이렇게 하세요 |
|---|---|
| `STOPPED: OpenAlex rate limit…` | OpenAlex 하루 사용량이 바닥났습니다. `OPENALEX_API_KEY`를 등록하거나(3단계) 한국 시간 오전 9시(00:00 UTC)까지 기다리세요. 반복해서 재시도하지 마세요. |
| "Semantic Scholar skipped … HTTP 429" | Semantic Scholar가 요청을 제한하고 있습니다. 지도는 OpenAlex만으로도 완성됩니다. 키가 있으면 나아지지만, 키가 있어도 가끔 제한에 걸립니다. |
| "`claude` CLI not found: text similarity skipped" | 스킬이 실행되는 셸의 `PATH`에 `claude`가 없습니다. 경로를 고치거나, 인용 유사도만 쓴 지도로 만족하세요. |
| "abstract only"나 "title only" 논문이 많음 | 유료 출판사 비중이 큰 분야에서는 흔합니다. `CORE_API_KEY`를, 공학 계열이라면 `ELSEVIER_API_KEY`도 등록하세요. |
| 같은 논문이 두 번 나옴 | OpenAlex가 한 논문을 두 레코드로 갖고 있는 경우입니다. Claude에게 중복을 빼 달라고 하세요. |
| 링크 없이 파일 경로만 나옴 | 사용 중인 클라이언트가 아티팩트 게시를 지원하지 않는 경우입니다. HTML 파일을 브라우저로 여세요. 외부 파일 없이 단독으로 열립니다. |
| 디스크 사용량 | 캐시는 `~/.cache/simgraph`에 있습니다(API 응답은 7일 뒤 만료, 모델 호출 결과는 계속 보관). 폴더를 지우면 초기화됩니다. |

## 비용과 개인정보 요약

- 첫 빌드에 Claude Code 로그인으로 Haiku 사용량 약 $0.2~0.8이 듭니다. 구독 요금제라면 요금제 사용량에서 차감됩니다. 캐시된 재빌드와 `--no-read`는 비용이 없습니다.
- 키는 내 컴퓨터에만 있습니다. 논문 ID와 제목은 학술 API(OpenAlex, Semantic Scholar, arXiv, Crossref, CORE)로, 논문 본문은 내 로그인을 거쳐 Claude로 갑니다. 개인 정보는 보내지 않습니다.
- 출판사 API(Elsevier)에서 받은 본문은 모델이 짧은 논문 카드를 쓰는 데만 쓰고, 지도에 그대로 옮기지 않습니다.

## 분야별 본문 확보율

- AI, ML, 물리 분야는 거의 모두 arXiv에 있어 약 93%를 본문까지 읽습니다.
- 유료 출판사 비중이 큰 분야는 낮습니다. 구조공학 시험에서는 본문 19%, 초록 46%, 제목만 35%였습니다. 지도에는 논문마다 무엇을 읽었는지 표시됩니다.
