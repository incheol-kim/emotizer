**한국어** · [English](README.en.md) · [日本語](README.ja.md)

# emotizer

MIDI 연주에 표정을 그려 넣는 프로그램들의 모음입니다.

| 폴더 | 무엇 | 상태 |
|---|---|---|
| `string/` | **[String Emotizer](https://github.com/incheol-kim/emotizer/tree/main/string).** 현악 트랙에 expression(CC11)·modulation(CC1)·vibrato(CC21) 곡선을 AI 기반으로 그려 줍니다. 브라우저에서 보고 듣고 저장하고, 명령 한 줄로도 됩니다 | 첫 판이 돌아갑니다: 화면, 재생, 저장, 명령, 학습한 모델로 그리는 엔진. 들어 보고 다듬는 일이 남았습니다 |

**내려받기:** git을 쓰지 않는다면 [String Emotizer 0.0.3 zip 파일](https://github.com/incheol-kim/emotizer/archive/refs/tags/v0.0.3.zip)(약 45MB)을 받아 압축을 풀면 됩니다. 쓰는 법은 아래 설명서에, 다른 버전과 버전마다 바뀐 점은 [릴리스](https://github.com/incheol-kim/emotizer/releases)에 있습니다.

## 문서

- **String Emotizer 설명서: <https://incheol-kim.github.io/emotizer/string/docs/manual.html>** (빠른 시작, 화면의 항목마다의 설명, 그림). 같은 것이 파일 하나로 `string/docs/manual.html`에 들어 있습니다
- `string/README.md`: String Emotizer 쓰는 법 (요약)
- `string/docs/render-research.md`: render 엔진의 근거 (자료, 연구, 라이선스, 자료에서 본 것)
- `string/docs/licenses.md`: 넣어 쓰거나 받아 쓰는 것들의 출처와 라이선스

## 라이선스

MIT입니다(`LICENSE`). 함께 들어 있는 다른 사람의 것(미리듣기용 사운드폰트 등)은 각자의 라이선스를 따르며, `string/docs/licenses.md`에 적혀 있습니다.
