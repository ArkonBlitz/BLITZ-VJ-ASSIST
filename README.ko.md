# BLITZ VJ ASSIST

[日本語](README.md)　·　[English](README.en.md)　·　**한국어**

**DJ가 rekordbox에 다음 곡을 불러오는 순간, VJ는 그 곡에 맞는 영상을 준비할 수 있습니다.** DJ Sender가 각 덱의 곡 정보를 보내므로 화면을 공유하거나 채팅으로 곡명을 주고받을 필요가 없습니다. VJ는 영상을 미리 보고 DJ의 페이더에 맞춰 두 영상을 믹스한 뒤 OBS로 출력합니다.

VJ ASSIST는 [BLITZ PULSE](https://github.com/ArkonBlitz/BLITZ_PULSE)에서 독립한 앱입니다. 혼자서 DJ와 VJ를 겸하거나, 원격으로 최대 6명의 DJ를 초대해 본방송을 맡을 DJ를 선택할 수 있습니다.

## 다운로드

**[Windows 사전 릴리스 v0.6.0-windows.1](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/tag/v0.6.0-windows.1)**에 Apple Music과 Spotify의 곡 로드 오류 수정이 포함되어 있습니다. 같은 사전 릴리스에서 **DJ Sender와 VJ 본체를 모두 업데이트**하고 [덱 표시를 확인하세요](#windows에서-참여할-때). VJ용 ZIP에는 로컬 곡용 [AutoDeck](#한-대로-dj와-vj-겸임)도 포함되어 있습니다. 아래 표는 정식 버전 다운로드 링크입니다.

| 역할 | Windows x64 | Mac · Apple Silicon | Mac · Intel |
| --- | --- | --- | --- |
| VJ | [VJ ASSIST](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-Windows.zip) | [VJ ASSIST (시험판)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-AppleSilicon.zip) | [VJ ASSIST (시험판)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-Intel.zip) |
| DJ | [DJ Sender](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-Windows.zip) | [DJ Sender (시험판)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-AppleSilicon.zip) | [DJ Sender (시험판)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-Intel.zip) |

역할과 컴퓨터에 맞는 ZIP을 받으세요. **Python을 따로 설치할 필요가 없습니다.** Source code는 개발자용입니다. 처음에는 일본어로 표시됩니다. VJ 조작 화면이나 DJ Sender 상단에서 **한국어**를 선택하세요. Sender는 첫 실행 안내에서도 언어를 바꿀 수 있습니다. 앱별로 설정이 저장되며 곡명과 아티스트명은 원문 그대로 표시됩니다.

**Mac 버전은 macOS 14 이상에서 사용할 수 있는 시험판입니다.** ‘이 Mac에 관하여’에서 칩 종류를 확인하세요. 임시 서명만 적용했고 Apple 공증을 받지 않아 macOS에서 실행을 차단할 수 있습니다. 자동 테스트는 통과했지만 실제 Mac에서 DJ 장비, rekordbox, SYNCROOM, OBS와의 연동은 검증하지 않았습니다.

| 역할 | 사용할 앱 | 시작하기 |
| --- | --- | --- |
| VJ | VJ ASSIST + OBS | [영상 출력 테스트](#영상-출력-테스트) 후 [DJ 초대](#원격-dj-초대) |
| DJ | rekordbox + DJ Sender | 개인 초대 코드로 [DJ로 참여](#dj로-참여) |
| 한 대로 DJ와 VJ 겸임 | rekordbox + VJ ASSIST | [로컬 모드](#한-대로-dj와-vj-겸임) |

**Sender는 곡 정보와 조작 정보를 보냅니다.** 오디오를 전달하려면 DJ와 VJ가 같은 SYNCROOM 룸에 입장하세요. Sender 없이도 VJ가 음악을 들으면서 직접 영상을 전환할 수 있습니다.

## 영상 출력 테스트

먼저 VJ 앱과 로컬 영상 한 편만 준비하세요. DJ 연결과 OBS 설정은 나중에 해도 됩니다.

1. **Windows** — ZIP 압축을 풀고 `BLITZ-VJ-ASSIST.exe`를 실행합니다. 검은색 콘솔 창은 열어 두세요. **Mac** — `BLITZ-VJ-ASSIST.app`을 응용 프로그램 폴더로 옮겨 실행합니다. 시작 창에서 **조작 화면 열기**를 누르고 창은 열어 두세요.
2. 브라우저가 자동으로 열리지 않으면 [VJ 조작 화면](http://127.0.0.1:8770/)을 여세요. 처음에 PROGRAM에 움직이는 배경이 보이면 정상입니다. 무음일 때도 이 배경이 표시됩니다.
3. **음원·영상 설정 → 영상 폴더 → 찾아보기**에서 폴더를 선택하고 **영상 목록 갱신**을 누릅니다. 영상을 선택하면 PREVIEW에서 소리 없이 미리 볼 수 있습니다.
4. **본방송 출력**을 누르면 확인 창 없이 즉시 [출력 화면](http://127.0.0.1:8770/output)에 영상이 나갑니다. 다음 영상은 **대기 등록**으로 NEXT에 넣고 **대기 영상 출력**으로 전환하세요.

Windows에서 종료하려면 **수신 중지**를 누른 다음 콘솔 창에서 **Ctrl+C**를 누르세요.

## OBS에 영상과 오디오 넣기

VJ 컴퓨터에서 OBS를 열고 소스 두 개를 추가합니다.

| OBS 소스 | 설정 |
| --- | --- |
| 브라우저 | `http://127.0.0.1:8770/output`을 입력하고 **1920 × 1080**으로 설정합니다. 조작 화면의 **OBS URL 복사**를 사용해도 됩니다. |
| 오디오 입력 캡처 | Windows에서는 `Yamaha SYNCROOM Driver`, Mac에서는 SYNCROOM 소리가 들어오는 Core Audio 입력을 선택합니다. 요청이 뜨면 마이크 접근을 허용하세요. |

VJ ASSIST의 **AUDIO IN**에서 같은 입력을 선택하고 **수신 시작**을 누르세요. 미터가 움직이는지 확인하고 테스트 녹화를 해 보세요. 데스크톱 오디오로 같은 소리가 두 번 들어가지 않도록 주의하세요.

**Windows에서 모노로 들릴 때**는 왼쪽과 오른쪽에 번갈아 소리를 내 보세요. 개발용 Windows 환경에서는 FlexASIO를 설치하고 SYNCROOM의 ASIO 입력에 좌우 채널을 따로 지정한 뒤 스테레오로 들렸습니다. 장비와 연결 방식에 따라 다를 수 있으니 수신 측과 OBS 녹화본 모두에서 좌우를 확인하세요.

VRChat에서는 OBS로 송출한 뒤 스트리밍 서비스의 **시청용 URL**을 월드 플레이어에 입력합니다. `127.0.0.1` 주소는 VJ 컴퓨터에서만 열립니다.

## 원격 DJ 초대

1. VJ 컴퓨터에 [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/)를 설치합니다. PowerShell 또는 터미널에서 `cloudflared --version`으로 버전을 확인한 뒤 VJ ASSIST를 실행합니다.
2. **음원·영상 설정 → DJ 곡 시작에 맞추기**에서 **외부 DJ 초대(VPN 불필요)**를 선택하고 **초대 만들기**를 누릅니다.
3. DJ LINEUP의 각 슬롯에서 **초대 코드 복사**를 누르고 해당 DJ 본인에게만 코드를 전달합니다. 최대 6명이 미리 연결할 수 있습니다.
4. 곡 정보가 도착하면 해당 슬롯에서 **본방송 DJ로 선택**을 누릅니다. 방송 중에도 대기 중인 다음 DJ의 영상을 미리 준비할 수 있습니다.

시험용 중계 기능은 [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/)를 사용합니다. 외부에 공개되는 것은 중계용 접속 지점뿐입니다. 초대를 종료하거나 VJ ASSIST를 재시작하면 기존 코드는 만료됩니다. 아무도 연결하지 않은 채 15분이 지나도 새 코드가 필요합니다.

## DJ로 참여

1. rekordbox를 좌우 2덱 화면으로 설정하고 DJ Sender ZIP의 압축을 풉니다. Windows에서는 `BLITZ-VJ-ASSIST-DJ-Sender.exe`를 실행합니다. Mac에서는 `BLITZ-VJ-ASSIST-DJ-Sender.app`을 응용 프로그램 폴더로 옮겨 실행합니다.
2. 첫 실행 안내에서 본인의 초대 코드를 붙여 넣고 공유할 정보를 확인한 뒤 **연결 및 전송**을 누릅니다. **건너뛰기**를 선택했다면 기본 화면에서 연결할 수 있습니다.
3. 두 덱에 서로 다른 곡을 불러옵니다. 파란색 DECK 1과 주황색 DECK 2에 곡이 정확히 표시되는지, VJ에게도 같은 곡이 보이는지 확인하세요. 좌우가 바뀌었다면 연결 전에 **설정**에서 좌우를 반전하세요. 오디오는 SYNCROOM으로 따로 보냅니다.

**VJ에게 공유되는 정보** — 대기 중에도 미리 듣는 곡과 미확정 후보의 곡명·아티스트명, 지원되는 재생 정보와 MIDI 값이 전달됩니다. 화면 매칭은 DJ 컴퓨터 안에서 처리합니다. 화면 이미지, 음원 파일, 파일 경로, 컬렉션 XML은 VJ에게 보내지 않습니다.

### Windows에서 참여할 때

Windows 사전 릴리스에서 Apple Music과 Spotify를 사용하려면 Sender의 **자동 매칭**을 켜세요. rekordbox에서 좌우 2덱의 MASTER, 곡명, 아티스트가 보이도록 합니다. 서로 다른 곡을 불러온 뒤 Sender와 VJ 화면의 같은 DJ 슬롯에서 양쪽 덱의 곡명을 비교하세요. 컬렉션 반영이나 Spotify 곡명 조회가 늦어져도 화면 표시를 여러 번 확인합니다.

곡이 확인되면 **LOAD**로 표시되고 재생 위치가 움직이면 **PLAY**로 바뀝니다. **스트리밍 곡 읽기 보류**가 계속되면 곡명 표시 영역을 넓히거나 재생 전에 **곡 지정**으로 수정하세요. rekordbox 6과 XML 전용 모드는 로컬 곡만 지원합니다.

스트리밍을 지원하는 환경에서는 Spotify 곡명 보완이 기본으로 켜져 있습니다. 이 기능은 후보 곡의 공개 트랙 ID를 Spotify에 전송합니다. 연결 전 **설정**에서 끌 수 있습니다. 재생 정보 감지는 rekordbox 7.2.18과 7.3.0을 대상으로 합니다. PLAY 상태는 재생 위치 변화로 추정하며 MASTER와 재생 위치를 읽으려면 관리자 권한이 필요할 수 있습니다. rekordbox 6은 로컬 곡 불러오기만 시험 지원합니다. 스트리밍과 PLAY 자동 믹스는 지원하지 않습니다.

### Mac에서 참여할 때

화면 매칭을 사용하려면 **시스템 설정 → 개인정보 보호 및 보안**에서 화면 기록을 허용하세요. 필요하면 Sender를 재시작하고 다시 연결합니다. rekordbox 창을 최소화하지 말고 곡명이 보이도록 넓히세요. Apple Music과 Spotify 등에서 서로 다른 곡을 불러오면 재생하지 않아도 확인할 수 있습니다. Sender는 Mac 안에서 곡명과 아티스트명을 여러 번 읽어 대조합니다. Sender에 스트리밍 계정 정보나 API 키를 입력할 필요는 없습니다. 제목이 잘리거나 잘못 인식되면 **곡 지정**으로 수정하세요.

화면 매칭을 꺼도 됩니다. 연결 후 연 로컬 파일은 후보 목록에서 **덱 지정**으로 좌우를 지정할 수 있습니다. 곡 목록이 비어 있다면 전송을 종료하고 **설정**에서 rekordbox로 내보낸 컬렉션 XML을 선택한 뒤 다시 연결하세요.

Mac용 Sender는 PLAY와 MASTER를 가져오지 않습니다. **본방송 출력**으로 직접 전환하거나 두 덱에 영상을 배정하고 **채널 페이더** 또는 **채널 + 크로스**를 사용하세요. PLAY 자동 믹스에는 지원되는 Windows DJ 환경이 필요합니다.

## 한 대로 DJ와 VJ 겸임

### Windows에서 AutoDeck 사용하기

**rekordbox에 로컬 곡을 불러오면 영상을 준비합니다. DDJ-FLX4의 PLAY를 눌러 재생하고 양쪽 채널 페이더로 영상을 섞으세요.** 초대 코드나 DJ Sender는 필요 없으며 Bridge도 따로 실행할 필요가 없습니다.

1. rekordbox를 좌우 2덱으로 표시하고 두 곡명이 보이도록 창을 최소화하지 마세요.
2. `Start-VDJ.bat`를 실행합니다. 배포 ZIP에 이 파일이 없다면 [main 소스 ZIP](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/archive/refs/heads/main.zip)의 압축을 풀고 64비트 Python 3.11을 설치한 뒤 `setup.bat`를 한 번 실행하세요. 검은 창은 열어 두세요. [조작 화면](http://127.0.0.1:8770/)의 MIXER에서 **채널 페이더**를 유지하고 양쪽 페이더를 한 번씩 움직입니다.
3. 곡을 불러온 뒤 DJ LOAD에서 덱 번호, 곡명, 영상 등록 정보를 확인합니다. **PLAY 대기 중**이 표시되면 FLX4 본체에서 해당 덱의 **PLAY**를 누르세요. **PLAY 수신 완료**로 바뀌면 왼쪽 페이더로 덱 1을, 오른쪽으로 덱 2를 조절합니다.
4. OBS 브라우저 소스에 `http://127.0.0.1:8770/output`을 입력합니다. 양쪽 페이더를 올린 상태에서 덱 2의 PLAY만 누르면 대기 중인 덱 1은 보이지 않고 덱 2의 영상만 나옵니다. 오디오는 OBS에서 별도로 설정합니다.

수동 배정을 우선합니다. 자동 배정은 곡명과 아티스트가 완전히 일치하는 영상을 VJ DB에서 먼저 찾습니다. 일치하는 항목이 없고 BLITZ PULSE 참조를 켠 경우에는 그쪽도 확인합니다. 후보가 한 편이고 재생 가능한 경우에만 자동으로 배정합니다. 부분 일치나 여러 후보가 있으면 직접 선택하세요. **파일 전환**과 **파일 매칭**은 rekordbox가 연 파일과 양쪽 덱 표시를, **화면 매칭**은 화면과 라이브러리를 대조한 결과입니다. **로드 확인 중**에는 해당 덱의 이전 영상을 숨깁니다.

FLX4 본체의 MIDI PLAY 신호로 재생을 시작합니다. 페이더를 먼저 올리거나 rekordbox 화면에서 재생을 눌러도 대기 상태가 유지됩니다. 로컬 영상과 YouTube 영상은 반복 재생됩니다. 곡을 일시 정지해도 영상은 계속 재생되며 다시 PLAY를 눌러도 처음으로 돌아가지 않습니다. 곡을 바꾸면 해당 덱만 다시 PLAY를 기다립니다.

배포판에서는 `Start-VDJ.bat`가 `BLITZ-VJ-ASSIST.exe --auto-decks`를 실행합니다. 소스판과 배포판 모두 이 실행 파일로 시작하면 `%LOCALAPPDATA%\BLITZ VJ ASSIST`의 설정과 DB를 사용합니다. 이미 실행 중이라면 기존 조작 화면이 열립니다. 모드를 바꾸려면 먼저 VJ ASSIST를 종료하세요.

### 일반 모드에서 Bridge 사용하기

Windows에서는 rekordbox를 열고 VJ용 ZIP의 `Start-Bridge.bat`와 `BLITZ-VJ-ASSIST.exe`를 실행하세요. Mac 본체에는 Bridge가 내장되어 있고 화면 매칭을 사용합니다. **한 대로 VDJ·송수신 테스트(외부 전송 없음)**를 선택한 뒤 **DJ 연결**을 누르세요. 혼자 사용할 때는 초대 코드와 Sender가 필요 없습니다.

외부 DJ와 교대하는 행사에서는 본인도 슬롯 하나를 사용해 Sender로 연결하고 음량 연동에서 **나(이 PC)**를 지정하세요.

## 곡에 맞는 영상 저장하기

1. DJ LOAD에서 곡명을 누르고 DJ 번호와 덱을 확인합니다.
2. 로컬 영상 또는 YouTube, 니코니코 검색 결과를 PREVIEW에서 확인합니다. 링크가 있으면 **URL 확인**을 사용합니다.
3. **VJ DB에 저장**을 누르면 다음에도 같은 영상을 사용할 수 있습니다. **이번만 배정**은 해당 덱의 곡이 바뀌면 해제됩니다.
4. 지원되는 Windows DJ의 재생 정보에 맞추려면 MIXER의 **연동 끄기**를 **PLAY 자동 믹스**로 바꿉니다. 재생 중에 저장하면 바로 방송에 나갈 수 있으니 준비 중에는 연동을 꺼 두세요. **AutoDeck에서 FLX4의 PLAY를 사용할 때는 채널 페이더를 유지하세요.**

PLAY 자동 믹스에서는 직접 배정한 영상이 최우선입니다. 저장된 영상은 곡명과 아티스트명에서 공백을 제외하고 완전히 일치하는 항목을 우선합니다. 두 항목의 앞 다섯 글자씩만 일치해도 후보가 한 편이면 자동으로 사용할 수 있습니다. 여러 편이 남으면 직접 선택하세요. 기존 DB가 감지되면 **BLITZ PULSE에 저장된 영상 사용**으로 원본을 변경하지 않고 불러올 수 있습니다.

### 두 덱의 영상 믹스하기

각 덱에 영상을 배정하고 방송 전에 양쪽 채널 페이더와 크로스페이더를 한 번씩 움직이세요. 두 영상이 페이더에 맞춰 섞이는지 확인합니다. ‘—’는 값이 아직 도착하지 않았다는 뜻이고, 0은 닫힌 상태입니다.

| 컨트롤러 | 지원 범위 |
| --- | --- |
| DDJ-FLX4 / FLX2 | CH 1·2 채널 페이더와 크로스페이더. FLX2는 모의 신호로 확인했습니다. |
| DDJ-FLX10 | CH 1·2 채널 페이더, 크로스페이더, A / THRU / B 배정 시험 지원. CH 3·4는 지원하지 않습니다. |
| 기타 MIDI 기기 | Windows VJ용 ZIP의 `Setup-MIDI.bat`로 페이더 3개를 등록할 수 있습니다. |

FLX10은 소리를 내기 전에 각 배정을 한 번 바꿨다가 되돌리고 Sender 표시를 확인하세요. THRU 채널에는 크로스페이더가 적용되지 않습니다. `A*`와 `B*`는 신호 수신 전 임시 값입니다. 실제 FLX10에서는 검증하지 않았습니다. 표시가 맞지 않으면 **채널 페이더**를 사용하세요.

## 대기 중인 DJ의 소리도 들릴 때

본방송 DJ를 선택하는 것만으로는 SYNCROOM의 음량이 바뀌지 않습니다. 음량 연동을 별도로 설정하세요.

1. DJ LINEUP의 **SYNCROOM 음량 연동**에서 **포트 준비**를 누릅니다. Mac에서는 CoreMIDI 가상 포트를 사용합니다.
2. SYNCROOM 일반 설정에서 MIDI 제어를 켜고 MIDI IN을 `VJ ASSIST Receive`, MIDI OUT을 `--`로 설정합니다.
3. 원격 DJ마다 현재 SYNCROOM 멤버 번호를 지정하고 **적용 및 연동 켜기**를 누릅니다. 본인 슬롯은 **나(이 PC)**로 지정합니다. **내 모니터 음량도 연동**을 켜면 대기 중에는 내 모니터만 음소거되고 룸 송신 음량은 유지됩니다.

예를 들어 DJ 1이 상대방이고 DJ 6이 본인이라면, 상대방의 멤버 번호가 실제로 1일 때만 DJ 1을 멤버 1에 연결하고 DJ 6은 **나(이 PC)**로 지정합니다. 배정하지 않은 멤버의 소리는 계속 들립니다. 입퇴장이나 순서 변경 후에는 번호를 다시 확인하세요. 연동을 꺼도 마지막 음량은 유지됩니다.

## 문제 해결

| 증상 | 먼저 확인할 내용 |
| --- | --- |
| 조작 화면이 열리지 않음 | Windows 콘솔 또는 Mac 시작 창의 메시지를 확인하세요. 소스 버전이 이미 실행 중이면 종료하세요. |
| 이전 곡이 남거나 덱이 미확정임 | 좌우 2덱 화면, 화면 매칭, 좌우 설정을 확인하고 **곡 지정** 또는 **덱 지정**을 사용하세요. |
| 곡명은 보이지만 영상이 바뀌지 않음 | [AutoDeck](#한-대로-dj와-vj-겸임)에서는 **채널 페이더**와 **PLAY 수신 완료**, 원격 연결에서는 본방송 DJ와 PLAY 자동 믹스를 확인하세요. HOLD, 영상 배정, 페이더 값과 OBS 로딩 상태도 확인하세요. |
| OBS에서만 버퍼링이 발생함 | PREVIEW와 OBS는 영상을 따로 재생합니다. 로컬 영상으로 테스트한 후 필요하면 해당 OBS 브라우저 소스만 새로 고치세요. 영상이 처음부터 재생될 수 있습니다. |
| 초대 코드로 연결할 수 없음 | 슬롯 중복 사용, 코드 만료, cloudflared 설치 여부를 확인하세요. 15분 동안 연결된 DJ가 없었다면 코드를 다시 발급하세요. |

## 업데이트와 개발

### Windows 설정과 업데이트

파일 탐색기 주소 표시줄에 `%LOCALAPPDATA%\BLITZ VJ ASSIST`를 입력하세요. 곡과 영상의 연결 정보는 `data/assist-v1.sqlite3`에 저장됩니다. 영상 파일은 원래 폴더에 남아 있습니다.

- **업데이트** — VJ ASSIST와 Bridge를 종료하고 설정 폴더를 백업한 뒤 새 ZIP을 다른 폴더에 풀어 주세요. 새 EXE를 실행하고 OBS 브라우저 소스를 새로 고치세요.
- **소스 버전에서 이전** — EXE를 처음 실행하기 전에 소스 버전을 종료하세요. 위 설정 폴더를 만들고 기존 `data` 폴더를 복사합니다. 이미 사용 중인 데이터가 있다면 덮어쓰지 않도록 주의하세요. 설정과 DB는 자동으로 이전되지 않습니다.

### Windows에서 소스 실행 및 빌드

[소스 ZIP](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/archive/refs/heads/main.zip)의 압축을 풀고 [64비트 Python 3.11](https://www.python.org/downloads/windows/)을 설치합니다. `setup.bat`를 실행한 뒤 AutoDeck은 `Start-VDJ.bat`, 일반 모드는 `start_assist.bat`로 시작하세요. 일반 모드의 로컬 연결은 `start_bridge.bat`, MIDI 등록은 `setup_assist_midi.bat`, Sender는 `start_sender.bat`를 사용합니다. 명령줄 버전인 `start_assist_dj.bat`에는 별도 Bridge가 필요합니다.

설치 후 PowerShell에서 다음 테스트를 실행합니다. 브라우저 테스트에는 Node.js가 필요합니다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test tests/test_assist_output.mjs tests/test_assist_preview.mjs
```

Windows 배포용 ZIP을 만들려면 아래 명령을 실행하세요. 결과는 `dist/`에 저장됩니다.

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\package_assist_vj.ps1
.\scripts\package_assist_dj.ps1
```

### macOS 빌드

GitHub Actions에서 **Mac VJ ASSIST** 또는 **Mac DJ Sender**를 실행합니다. Apple Silicon과 Intel용 앱을 각각 빌드하고 압축을 푼 뒤 자체 테스트를 실행합니다. Sender는 암호화된 로컬 송수신도 확인합니다.

직접 빌드하려면 Xcode의 Swift 컴파일러, macOS 14 이상 SDK와 Tk가 포함된 Python 3.11을 준비합니다. VJ 본체는 새 가상 환경에서 아래 명령으로 빌드하세요.

```sh
python -m pip install --only-binary=:all: -r requirements-mac-vj.txt
python scripts/package_mac_dj.py --vj
```

DJ Sender는 저장소 최상위 폴더에서 별도의 가상 환경을 만들어 빌드합니다.

```sh
python3.11 -m venv .venv-mac
.venv-mac/bin/python -m pip install --only-binary=:all: -r requirements-mac-dj.txt
.venv-mac/bin/python scripts/package_mac_dj.py
```

결과는 `dist/`에서 파일명이 `macOS-AppleSilicon.zip` 또는 `macOS-Intel.zip`으로 끝나는 ZIP으로 확인할 수 있습니다.

## 외부 서비스와 라이선스

로컬 곡 매칭에는 API 키가 필요 없습니다. YouTube Data API 검색을 사용하려면 `.env`의 `YOUTUBE_API_KEY`에 본인 키를 설정하세요. 외부 영상은 임베드 제한이나 네트워크 상태에 따라 재생되지 않을 수 있습니다. 사용 허가를 받은 음악과 영상만 이용하고 각 서비스의 이용 약관을 확인하세요.

[GPL v3](LICENSE) · [외부 구성 요소와 서비스](THIRD_PARTY_NOTICES.md) · [오디오 지문, LIVE FX 및 고급 설정(일본어)](docs/VJ_ASSIST.md) · [Mac DJ 안내(일본어)](docs/DJ_Mac.txt) · [Mac VJ 안내(일본어)](docs/VJ_Mac.txt) · [Windows DJ 안내(일본어)](docs/DJ_Sender.txt)
