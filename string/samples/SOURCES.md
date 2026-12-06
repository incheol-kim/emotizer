# 시험 곡 묶음

render를 눈과 귀로 평가할 때 쓰는 공개 MIDI입니다. 모두 퍼블릭 도메인이거나 CC0이라 저장소에 그대로 넣었습니다. 받은 날은 2026-12-06입니다.

## Mutopia Project (퍼블릭 도메인)

LilyPond로 조판한 악보에서 나온 MIDI입니다. 받은 그대로이고 이름만 바꿨습니다. 각 곡의 폴더 주소는 `https://www.mutopiaproject.org/ftp/` 뒤에 아래 경로를 붙인 것입니다.

| 파일 | 곡 | 경로 (원래 파일) | 편성 | 볼 것 |
|---|---|---|---|---|
| `grieg-aases-death.mid` | 그리그, 페르 귄트 모음곡 1번 중 "오제의 죽음" Op.46-2 | `GriegE/O46/02-lamortdase-strings/` (`aasesdeath.mid`) | 현악 5부 (콘트라베이스 포함) | 느리고 긴 음, pp에서 ff까지 길게 부풀었다 잦아듦. 악보의 셈여림이 velocity에 들어 있음 |
| `grieg-anitras-dance.mid` | 그리그, 같은 모음곡 중 "아니트라의 춤" Op.46-3 | `GriegE/O46/03-anitrasdance/` (`anitrasdance.mid`) | 나뉜 현악 + 트라이앵글 | 짧은 음과 피치카토. 트랙 이름이 거의 비어 있음 |
| `mozart-k525-1.mid`, `mozart-k525-2.mid` | 모차르트, 아이네 클라이네 나흐트무지크 K.525의 1·2악장 | `MozartWA/KV525/MozartWA-KV525/` (`…-mov-01.mid`, `…-mov-02.mid`) | 현악 4부 | 빠른 악장과 느린 악장. 트랙 이름이 전부 비어 있음(프로그램 번호와 음역으로 악기를 알아내야 함) |
| `bach-bwv1043-double-concerto.mid` | 바흐, 두 대의 바이올린을 위한 협주곡 BWV 1043 | `BachJS/BWV1043/concerto-in-d-minor/` (`score.mid`, 세 파일 중 첫째) | 독주 바이올린 2 + 현악 + 콘티누오 | 두 독주 성부가 주고받음. 이름이 일부 비었고 현악의 프로그램 번호가 하프시코드(6)로 잘못 들어 있음. velocity가 전부 같음 |
| `mozart-k581-clarinet-quintet.mid` | 모차르트, 클라리넷 오중주 K.581 | `MozartWA/KV581/k581/` (`k581-score.mid`, 모음의 첫 파일) | 클라리넷 + 현악 사중주 | 현악이 아닌 트랙이 섞인 곡. velocity는 전부 127이고 셈여림은 CC7에 들어 있음 |
| `handel-hallelujah.mid` | 헨델, 메시아 중 "할렐루야" | `HandelGF/hallelujah/` (`combined-score.mid`) | 관악·팀파니·현악 4부·합창 | 현악이 아닌 트랙이 많음(remove, 트랙 off). 합창의 `:Bass`는 콘트라베이스가 아님 |
| `beethoven-coriolan.mid` | 베토벤, 코리올란 서곡 Op.62 | `BeethovenLv/O62/Coriolan/` (`coriolan.mid`) | 2관 편성 관현악 (첼로와 콘트라베이스가 따로) | 관현악 속의 현악. 트랙 12개 |

## OpenScore String Quartets (CC0-1.0)

`https://github.com/OpenScore/StringQuartets`의 MuseScore 악보를 MuseScore Studio 4.7.7로 MIDI로 바꾼 것입니다(`MuseScore4.exe -o 곡.mid 악보.mscz`). 전 악장이 한 파일에 들어 있어 23–29분씩 됩니다. MuseScore는 악보의 셈여림을 velocity와 CC2에 써 넣습니다(트랙마다 수만 개).

| 파일 | 곡 | 저장소 안의 악보 | 볼 것 |
|---|---|---|---|
| `haydn-op76-3-emperor.mid` | 하이든, 현악 사중주 Op.76-3 "황제" | `scores/Haydn,_Joseph/String_Quartet_in_C_major,_Hob.III77,_Op.76_No.3/sq20428156.mscz` | 2악장: 같은 선율이 네 악기를 차례로 옮겨 다님(누가 선율인지 알아내기) |
| `tchaikovsky-quartet-1.mid` | 차이콥스키, 현악 사중주 1번 Op.11 | `scores/Tchaikovsky,_Pyotr_Ilyich/String_Quartet_No.1,_Op.11/sq11738245.mscz` | 2악장 안단테 칸타빌레. 박자가 자주 바뀜(9/8, 12/8) |
| `borodin-quartet-2.mid` | 보로딘, 현악 사중주 2번 | `scores/Borodin,_Alexander/String_Quartet_No.2/sq10675759.mscx` | 3악장 녹턴: 첼로가 선율 |
| `dvorak-quartet-12-american.mid` | 드보르자크, 현악 사중주 12번 Op.96 "아메리카" | `scores/Dvořák,_Antonín/String_Quartet_No.12,_Op.96_(“American”)/sq8885439.mscx` | 2악장: 반복하는 반주 위의 선율 |

## 참고

- Mutopia의 다른 곡 가운데 "Creative Commons Attribution-ShareAlike"로 표시된 것(비발디 사계, 바흐 Air의 관현악판 등)은 넣지 않았습니다.
- 긴 파일에서 한 악장만 듣고 싶을 때는 DAW에서 잘라 쓰거나, 화면에서 그 대목으로 옮겨 듣습니다.
