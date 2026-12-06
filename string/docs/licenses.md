# 출처와 라이선스

## 이 프로젝트의 라이선스

**MIT**입니다. 전문은 저장소 맨 위의 `LICENSE`에 있습니다. 이 프로젝트에서 만든 것, 곧 코드와 문서, 그리고 여기서 학습한 모델(`string/models/`)에 적용됩니다.

함께 들어 있는 다른 사람의 것(사운드폰트, GitHub 아이콘, 시험용 MIDI)은 아래에 적힌 각자의 라이선스를 그대로 따릅니다.

## 다른 곳에서 온 것

String Emotizer가 넣어 쓰거나 받아 쓰는 것들입니다. 연구에 참고만 한 자료(쓰지 않기로 한 것 포함)는 `render-research.md`에 있습니다.

### 프로그램을 쓸 때 필요한 것

| 무엇 | 어디에 쓰나 | 라이선스 | 어떻게 오나 |
|---|---|---|---|
| uv (Astral) | Python과 패키지 설치, 실행 | Apache-2.0 / MIT | 미리 설치 (`run.bat`이 없으면 방법을 알려 줌) |
| Python 3.12 | 실행 환경 | PSF | uv가 받음 |
| mido 1.3 | MIDI 파일 읽기와 쓰기 | MIT | uv가 PyPI에서 |
| NumPy 2 | 곡선 계산 | BSD-3-Clause 외 | uv가 PyPI에서 |
| ONNX Runtime 1.32 | 세기 모델 실행 | MIT | uv가 PyPI에서 |

정확한 버전은 `string/uv.lock`에 있습니다. 화면(`string/web/`)은 외부 라이브러리 없이 브라우저의 기능만 씁니다(사운드폰트를 읽고 재생하는 부분도 이 프로젝트에서 쓴 코드입니다).

### 저장소에 들어 있는 것

| 무엇 | 출처 | 라이선스 |
|---|---|---|
| `string/models/dynamics.onnx` (세기 모델) | 이 프로젝트에서 학습한 것(`string/research/train_dynamics.py`). 학습 자료는 **MID-FiLD** — Ryu, Rhyu, Yoon, Kim, Yang, Kim, "MID-FiLD: MIDI Dataset for Fine-Level Dynamics", AAAI 2024, `github.com/pozalabs/MID-FiLD` | 자료: MIT, Copyright (c) 2024 Pozalabs. 자료 자체는 저장소에 넣지 않았고, 학습할 때 받아 씁니다 |
| `string/models/dynamics.pt` | 위 모델의 가중치(PyTorch 형식). 개인 스타일의 신경망 학습이 여기서 시작합니다 | 위와 같음 |
| `string/soundfonts/MuseScore_General.sf3` (미리듣기의 "MuseScore" 소리, 40MB) | MuseScore_General v0.2 (2020-05-13), `ftp.osuosl.org/pub/musescore/soundfont/MuseScore_General/`에서 받은 그대로입니다(SHA-256 `5b85b6c2…0b6fa3`). FluidR3 (Frank Wen, 2000–02) → FluidR3Mono (Michael Cowgill, 2014–17) → MuseScore_General (S. Christian Collins, 2018–19), Temple Blocks: Ethan Winer, Drumline Cymbals: Michael Schorsch | MIT. 저작권 표시와 라이선스 전문은 같은 폴더의 `MuseScore_General_License.md`, 설명은 `MuseScore_General_Readme.md` |
| 화면 오른쪽 위의 GitHub 아이콘 (`string/web/index.html` 안의 SVG) | GitHub의 Octicons (`github.com/primer/octicons`)의 mark-github | MIT, Copyright (c) 2026 GitHub Inc. (허락 문구는 이 저장소의 `LICENSE`와 같은 MIT 전문입니다.) GitHub의 로고이며, GitHub 저장소로 가는 링크에만 씁니다 |
| `string/samples/`의 MIDI 12개 | Mutopia Project(퍼블릭 도메인), OpenScore String Quartets(CC0-1.0). 파일마다의 출처는 `string/samples/SOURCES.md` | 퍼블릭 도메인 / CC0-1.0 |

### 개발과 연구에만 쓰는 것

| 무엇 | 어디에 쓰나 | 라이선스 |
|---|---|---|
| pytest | Python 테스트 | MIT |
| Node.js | 화면의 순수 부분 테스트, 화면 점검 도구 | MIT 외 |
| Edge 또는 Chrome | 화면 점검 도구(`tools/dev/page_check.mjs`)가 이 컴퓨터의 것을 띄움 | 각자의 조건 |
| PyTorch | 모델 학습 (`string/research/`). 개인 스타일의 신경망 학습을 처음 할 때 uv가 받습니다 | BSD-3-Clause |
| ONNX, onnxscript | 모델을 파일로 내보내기 | Apache-2.0, MIT |
| Matplotlib | 곡선 그림 | PSF 계열 |
| MuseScore Studio 4 | 시험 곡을 악보에서 MIDI로 바꿀 때 한 번 씀 | GPL-3.0 (프로그램으로 실행만 함) |
| URMP (University of Rochester Multi-modal Music Performance dataset), `datadryad.org/dataset/doi:10.5061/dryad.ng3r749` | 비브라토 규칙의 숫자를 실제 현악 연주에 맞추고, 세기 곡선을 실제 연주와 견주는 데 씀 (`string/research/urmp*.py`). 자료는 저장소와 프로그램에 넣지 않았고, 거기서 잰 숫자만 엔진에 들어 있습니다 | CC0-1.0 (Dryad 사본). 자료를 만든 분들이 인용을 부탁한 논문: Bochen Li\*, Xinzhao Liu\*, Karthik Dinesh, Zhiyao Duan, Gaurav Sharma, "Creating a multi-track classical music performance dataset for multi-modal music analysis: Challenges, insights, and applications", IEEE Transactions on Multimedia, 2018 (\* equal contribution) |

## 지키는 것

- 프로그램에 넣거나 받아 쓰는 모델·자료·라이브러리는 상업적 사용과 재배포가 허용된 것만 씁니다.
- 라이선스 표시가 없는 코드(Director Musices)와 AGPL 코드(vsl-finesse)는 가져오지 않았습니다. 규칙은 공개된 논문의 내용으로 새로 썼습니다.
- render와 저장은 인터넷을 쓰지 않습니다. 처음 실행할 때 uv가 패키지를 받는 것, 그리고 개인 스타일의 신경망 학습을 처음 할 때 학습 환경(PyTorch 등)을 받는 것이 전부입니다.
- 라이브러리 측정에 쓰는 녹음(WAV)과 개인 스타일의 재료(MIDI), 거기서 만든 결과는 `string/user/`에만 있고 저장소에 올라가지 않습니다. 어디로도 보내지 않습니다.
