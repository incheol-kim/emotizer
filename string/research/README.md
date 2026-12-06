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
| `uv run python urmp.py` | URMP의 압축 파일(`data/urmp/Dataset.tar.gz`)에서 쓰는 것만 `data/urmp/extracted/`에 꺼냅니다: 모든 연주자의 음높이 곡선과 음, 악보, 현악의 녹음. 몇 분 걸립니다 |
| `uv run python urmp_vibrato.py` | 현악 연주자들의 비브라토(있는지, 깊이, 속도, 시작, 음을 따라가는 모양)를 재고, 같은 음에 엔진의 규칙이 그리는 것과 나란히 보여 줍니다. 그림은 `runs/urmp/vibrato.png` (`--again`: 다시 잼) |
| `uv run python urmp_fit.py` | 비브라토 규칙의 숫자를 연주자에 맞춥니다: 가장 잘 맞는 숫자, 맞추지 않은 곡에서의 점수, 작은 신경망과의 비교 (`--only`: 맞춤만, `--pin 이름=값`: 그 숫자는 고정) |
| `uv run python urmp_dynamics.py` | 녹음의 음량과 엔진의 세기 곡선을 견줍니다. 그림은 `runs/urmp/dynamics.png` |
| `uv run --with pytest python -m pytest test_urmp.py -q` | URMP 쪽 코드의 테스트 (자료 없이 돕니다) |
| `uv run python train_personal.py --home <사용자 폴더>` | 개인 스타일의 신경망 학습. 화면의 [스타일 학습(신경망)]이 이것을 실행합니다. `<사용자 폴더>/personal/material/`의 파일로 기본 모델(`string/models/dynamics.pt`)을 더 학습하고, 떼어 둔 곡선에서 기본 모델보다 나아질 때만 `<사용자 폴더>/personal/dynamics.onnx`를 씁니다 |

## 새 모델을 프로그램에 넣기

`runs/dynamics/<이름>/`의 `dynamics.onnx`와 `dynamics.json`을 `string/models/`에 복사하고, 같은 폴더의 `model.pt`를 `string/models/dynamics.pt`로 복사합니다(개인 스타일 학습이 여기서 시작합니다. 셋은 같은 학습에서 나온 것이어야 합니다). 프로그램은 `dynamics.json`에 적힌 특징 목록이 지금의 `render/features.py`와 같을 때만 그 모델을 씁니다(다르면 임시 엔진이 그립니다). 넣은 뒤 `uv run pytest`와 `look.py`로 확인합니다.

## 자료

| 자료 | 어디서 | 라이선스 | 비고 |
|---|---|---|---|
| MID-FiLD | `github.com/pozalabs/MID-FiLD` (`fetch_data.py`가 받음) | MIT, Copyright (c) 2024 Pozalabs | 세기 모델의 학습 자료 |
| URMP | `datadryad.org/dataset/doi:10.5061/dryad.ng3r749`의 `Dataset.tar.gz` (12.1GB) | CC0. 인용을 부탁한 논문: Li\*, Liu\*, Dinesh, Duan, Sharma, "Creating a multi-track classical music performance dataset for multi-modal music analysis: Challenges, insights, and applications", IEEE Transactions on Multimedia, 2018 | 실제 현악 연주. 비브라토 규칙의 숫자를 맞추고 세기 곡선을 견주는 데 씁니다. Dryad가 자동 내려받기를 막아 두어서 브라우저로 받아 `data/urmp/`에 둬야 합니다(자료의 README는 내려받는 사람에게 설문 작성도 부탁합니다). `urmp.py`가 그 안에서 쓰는 것만(1GB) 꺼냅니다 |
