# research/

String Emotizer의 render 엔진을 위한 연구 환경입니다. 자료를 들여다보고, 세기 모델을 학습하고, 프로그램이 읽는 파일로 내보냅니다. 프로그램을 쓰기만 하는 데는 이 폴더가 필요 없습니다.

무엇을 근거로 삼았고 무엇을 찾았는지는 `../docs/render-research.md`에 있습니다.

## 준비

```
cd string/research
uv sync                        환경을 만듭니다 (PyTorch, ONNX, Matplotlib; 처음 한 번, 3GB쯤 받습니다)
uv run python fetch_data.py    MID-FiLD를 data/에 받습니다 (5MB, SHA-256 확인)
```

- `pyproject.toml`은 PyTorch를 NVIDIA 그래픽 카드용(CUDA 13.0)으로 받게 되어 있습니다. 그래픽 카드가 없는 컴퓨터에서는 그 파일의 `torch = { index = … }` 줄과 `[[tool.uv.index]]` 묶음을 지우면 CPU용을 받습니다(학습이 1분 반에서 30분쯤으로 늘어납니다).
- `data/`와 `runs/`는 git에 넣지 않습니다.

## 명령

| 명령 | 하는 일 |
|---|---|
| `uv run python explore_midfild.py` | MID-FiLD의 현악 곡선이 무엇을 하는지: 숫자와 그림(`runs/explore/`) |
| `uv run python train_dynamics.py --name <이름>` | 세기 모델을 학습합니다. `runs/dynamics/<이름>/`에 시험 묶음 점수와 그림, `dynamics.onnx`, `dynamics.json`이 생깁니다. 기본값이 지금 프로그램에 든 모델의 설정입니다(은닉 64, 모델 넷, 36에폭) |
| `uv run python tune_style.py <이름>` | 모델에게 주는 "생동감" 값에 따라 시험 점수가 어떻게 달라지는지 |
| `uv run python look.py ../samples/<곡>.mid --from 0 --to 60 --out 그림.png` | 엔진이 한 곡에 대해 그리는 것: 노트, 역할, 세기 곡선, 비브라토, 곡 전체의 굴곡 |
| `uv run python train_personal.py --home <사용자 폴더>` | 개인 스타일의 신경망 학습. 화면의 [스타일 학습(신경망)]이 이것을 실행합니다. `<사용자 폴더>/personal/material/`의 파일로 기본 모델(`string/models/dynamics.pt`)을 더 학습하고, 떼어 둔 곡선에서 기본 모델보다 나아질 때만 `<사용자 폴더>/personal/dynamics.onnx`를 씁니다 |

## 새 모델을 프로그램에 넣기

`runs/dynamics/<이름>/`의 `dynamics.onnx`와 `dynamics.json`을 `string/models/`에 복사하고, 같은 폴더의 `model.pt`를 `string/models/dynamics.pt`로 복사합니다(개인 스타일 학습이 여기서 시작합니다. 셋은 같은 학습에서 나온 것이어야 합니다). 프로그램은 `dynamics.json`에 적힌 특징 목록이 지금의 `render/features.py`와 같을 때만 그 모델을 씁니다(다르면 임시 엔진이 그립니다). 넣은 뒤 `uv run pytest`와 `look.py`로 확인합니다.

## 자료

| 자료 | 어디서 | 라이선스 | 비고 |
|---|---|---|---|
| MID-FiLD | `github.com/pozalabs/MID-FiLD` (`fetch_data.py`가 받음) | MIT, Copyright (c) 2024 Pozalabs | 세기 모델의 학습 자료 |
| URMP | `datadryad.org/dataset/doi:10.5061/dryad.ng3r749`의 `Dataset.tar.gz` (12.1GB) | CC0 | Dryad가 자동 내려받기를 막아 두어서 브라우저로 받아 `data/urmp/`에 둬야 합니다. 비브라토를 실제 연주에 맞추는 데 쓸 예정이고, 아직 쓰지 않았습니다 |
