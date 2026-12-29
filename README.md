# BLITZ VJ ASSIST

**日本語**　·　[English](README.en.md)　·　[한국어](README.ko.md)

**離れた場所にいるDJが次の曲をロードしたら、VJの手元で映像を準備できます。** DJはrekordboxでいつも通りに選曲し、VJは届いた曲名から動画を選びます。画面共有や、次の曲名をチャットで伝える作業は不要です。

[BLITZ PULSE](https://github.com/ArkonBlitz/BLITZ_PULSE) から遠隔VJ向けの機能を独立させた、WindowsとMacでDJ・VJがつながる試験版です。**VJ ASSIST単体で動きます。** 1人でDJとVJを兼ねる場合にも使えます。

**最大6人のDJ・2デッキ対応。** WindowsとMacで使えます。VJとDJは画面上部でそれぞれ表示言語を選べます。初期設定は日本語で、Senderは初回ガイドから切り替えられます。設定は次回も残り、曲名やアーティスト名は原文のままです。

## ダウンロード

**[Windows プレリリース v0.6.0-windows.1](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/tag/v0.6.0-windows.1)**　Apple Music・SpotifyのLOAD修正を試す場合は、同じプレリリースから **DJ Sender と VJ本体の両方** を更新してください。[配信曲の確認手順](#windowsでdjとして参加する) を掲載しています。1台でローカル曲を使う方は、プレリリースのVJ用ZIPにある [AutoDeck](#自分でdjとvjを兼ねる) を使えます。

下の表は正式版のダウンロード先です。

| 担当 | Windows x64 | Mac · Apple Silicon | Mac · Intel |
| --- | --- | --- | --- |
| VJ | [VJ ASSIST](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-Windows.zip) | [VJ ASSIST (試験版)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-AppleSilicon.zip) | [VJ ASSIST (試験版)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-macOS-Intel.zip) |
| DJ | [DJ Sender](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-Windows.zip) | [DJ Sender (試験版)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-AppleSilicon.zip) | [DJ Sender (試験版)](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/releases/latest/download/BLITZ-VJ-ASSIST-DJ-Sender-macOS-Intel.zip) |

**Mac版はmacOS 14以降向けの試験版です。** Apple未公証で、実際の機材との接続は未検証です。どのZIPもPythonのインストールは不要です。

[Windowsで映像を出す](#windowsでまず1本ブラウザに映してみる)　・　[Macで映像を出す](#macでvjを担当する)　・　[DJを招待する](#vj側で招待を作る)　・　[1台で使う](#自分でdjとvjを兼ねる)

| 担当 | 何を使う？ | 何をする？ |
| --- | --- | --- |
| DJ | rekordbox ＋ DJ Sender | [Windows](#windowsでdjとして参加する)・[Mac](#macでdjとして参加する)で招待コードを使い、曲名やフェーダーの動きを送る |
| DJとVJ | SYNCROOM | 同じルームに入り、ステレオ音声を届ける |
| VJ | VJ ASSIST ＋ OBS | 曲に合う映像を選び、音と映像をまとめて配信する |

**Senderが送るのは曲情報と操作情報です。** DJの音はSYNCROOMから受け取ります。Senderなしでも、VJは音を聴きながら手動で映像を切り替えられます。

## MacでVJを担当する

**macOS 14以降、実機未検証・Apple未公証の試験版です。** VJ本体のZIPから `BLITZ-VJ-ASSIST.app` を「アプリケーション」に移して開きます。起動ウィンドウは開いたまま「操作画面を開く」を押してください。[Mac版VJの手順](docs/VJ_Mac.txt)も参照できます。OBSのブラウザソースは `http://127.0.0.1:8770/output` です。

- 音声はCore Audioを使用します。SYNCROOMの音が届く入力を用意し、AUDIO INとOBSの音声ソースをそれぞれ設定します。音声入力にはマイクの使用許可が必要です。
- 1台でVDJをする場合は「1台でVDJ・送受信テスト」を選びます。内蔵のBridgeと画面照合を使えます。MacのrekordboxからはPLAY・MASTERを取得できないため、映像はフェーダー連動または手動で切り替えてください。
- 外部DJを招待する場合はVJ側のMacにもcloudflaredが必要です。SYNCROOMの音量連動はCoreMIDIの仮想ポートを使います。

## Windowsでまず1本、ブラウザに映してみる

**VJ用、DJ用ともにPythonのインストールは不要です。** DJの参加やOBSの設定はあとで大丈夫です。手元の動画を1本用意してください。

1. **展開する**　Windows 64ビット版で `BLITZ-VJ-ASSIST-Windows.zip` を右クリックし「すべて展開」を選びます。GitHubの「Source code」は開発用です。
2. **起動する**　展開先の `BLITZ-VJ-ASSIST.exe` をダブルクリックします。起動には少し時間がかかります。黒いウィンドウは開いたままにします。
3. **画面を確認する**　ブラウザが開いたら、右側のPROGRAMを確認します。自動で開かないときは[操作画面](http://127.0.0.1:8770/) に進みます。
4. **動画を選ぶ**　「音源・映像設定」→「映像フォルダ」の「参照」で動画のあるフォルダを選び、「映像一覧を更新」を押します。候補を選ぶと、PREVIEWで無音の映像を確認できます。
5. **本番に出す**　「本番に出す」を押して、[出力画面](http://127.0.0.1:8770/output) に動画が映れば成功です。確認ダイアログは出ません。次の動画は「待機に入れる」でNEXTに置き、「待機から本番へ」で切り替えます。

最初に動く背景が出るのは正常です。これは動画を選ぶ前や無音時に使う生成映像です。終了するときは「受信停止」を押し、黒いウィンドウで **Ctrl+C** を押します。

## WindowsでOBSに音と映像を入れる

VJ ASSISTと同じPCでOBSを開き、「ソース」の **＋** から次の2つを追加します。

| OBSのソース | 入れるもの |
| --- | --- |
| ブラウザ | `http://127.0.0.1:8770/output`　幅 **1920**、高さ **1080** |
| 音声入力キャプチャ | `Yamaha SYNCROOM Driver` |

操作画面の「OBS URL をコピー」も利用できます。VJ ASSISTでは「AUDIO IN」で同じ入力を選び、「受信開始」を押すとメーターが動きます。テスト録画で左右の音と映像を確認し、デスクトップ音声との二重取りに注意してください。

**WindowsでSYNCROOMがモノラルに聞こえるとき**

開発時のWindows環境では、FlexASIOを導入し、SYNCROOMのASIO入力に左右別々のチャンネルを割り当てた後にステレオで聞こえることを確認しました。機器やルーティングによって結果は異なります。左だけ、次に右だけ音を出して、受信側とOBSのテスト録画で左右を確認してください。

VRChatで使うときは、OBSから配信先に送って、その**視聴用URL**をワールドのプレーヤーに入れます。`127.0.0.1` のURLはVJのPC内でだけ開けます。

## 離れたDJとつなぐ

### VJ側で招待を作る

1. VJのPCに [cloudflared](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/) をインストールし、WindowsのPowerShellまたはMacのターミナルで `cloudflared --version` が表示されることを確認します。インストール後にVJ ASSISTを起動します。
2. 「音源・映像設定」→「DJの曲頭に合わせる」→「外部DJを招待（VPN不要）」を選び、「招待を作成」を押します。
3. DJ LINEUPで担当枠の「招待コードをコピー」を押し、**そのDJ本人だけ**に伝えます。最大6人まで別々のコードで事前接続できます。
4. 曲名が届いたら該当枠の「本番DJにする」を押します。交代時も次のDJを選びます。待機中のDJの曲を選んで、先に映像を準備できます。

[Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/do-more-with-tunnels/trycloudflare/) を使う試験用の接続です。公開されるのは中継用の入口だけです。招待を終了するかVJ ASSISTを再起動すると、以前のコードは使えません。

### WindowsでDJとして参加する

**プレリリースでApple Music・Spotifyを使う場合**　DJ側で「曲名を自動照合」をONにし、rekordboxの左右2デッキでMASTER・曲名・アーティストを表示します。左右に別々の曲をロードし、SenderとVJの同じDJ枠でデッキ番号と曲名を確認してください。コレクションへの反映やSpotifyの曲名補完が遅れたときも、表示を複数回照合します。

曲名が確定した段階は **LOAD** です。再生位置の進行を確認して **PLAY** に切り替わります。「配信曲 読取保留」が続く場合は曲名欄を広げ、必要なら再生前に「曲を指定」で補正できます。rekordbox 6とXML専用モードはローカル曲のみ対応します。

1. **DJ用ZIP**を展開し、rekordboxを左右2デッキ表示にしてから `BLITZ-VJ-ASSIST-DJ-Sender.exe` を開きます。DJ用ZIPにはPythonとBridgeが入っています。
2. 初回ガイドで招待コードを貼り付け、送信内容を確認して「接続して送信」を押します。「スキップ」した場合も通常画面から接続できます。
3. 「送信中」になったら左右に違う曲をロードして、青のDECK 1とオレンジのDECK 2に正しい曲が出るか確認します。音は別途SYNCROOMに送ってください。

待機中も試聴・未確定の候補を含む曲名、アーティスト、再生情報、MIDI値をVJと共有します。自動照合ではrekordboxの表示をDJのPC内で読み取ります。画面画像や音源ファイルはVJに送りません。Spotify曲名補完は初期設定でONです。候補の公開トラックIDをSpotifyに問い合わせます。接続前の「設定」でOFFにできます。[DJ向けの説明書](docs/DJ_Sender.txt)

### MacでDJとして参加する

1. Appleメニューの「このMacについて」を開きます。チップがM1・M2などのApple製なら **Apple Silicon**、プロセッサがIntelなら **Intel** のZIPを選びます。ZIPを展開し、`BLITZ-VJ-ASSIST-DJ-Sender.app` を「アプリケーション」に移動します。
2. rekordboxを左右2デッキ表示にします。Senderの「設定」で **画面照合** がONになっていることを確認し、招待コードで接続します。音はSYNCROOMで送ります。
3. **macOS 14以降**で画面収録を許可します。必要なら「システム設定」→「プライバシーとセキュリティ」で画面収録の設定を確認し、Senderを再起動して接続し直してください。rekordboxは最小化せず、曲名が見えるようにウィンドウを広げてください。
4. **左にApple Music、右にSpotifyなど、別の曲をロード**し、SenderのDECK 1・2とVJ画面の両方に曲名が届くか確認します。再生は不要です。左右が逆なら接続前に「左右を反転」を選んでください。

画面照合はMac内で行います。rekordboxのウィンドウ上部から曲名とアーティストを読み取り、同じ結果を繰り返し確認してから反映します。Apple MusicやSpotifyのアカウント情報、APIキーは不要です。長い曲名の省略やレイアウトの違いで読み取りに失敗する場合があります。間違っていたら「曲を指定」で修正してください。

画面収録を許可しない場合は「画面照合」をOFFにできます。ローカル曲は接続後に開いたファイルの候補から「デッキを指定」で左右を選べます。曲一覧が空なら、送信を終了し、rekordboxのコレクションXMLを「設定」で選択して再接続してください。

Mac版DJ SenderはPLAY・MASTERを取得しません。**VJ側では「本番に出す」か、両デッキに映像を割り当てて「縦フェーダー」「縦 ＋ 横」を使ってください。** PLAY 自動MIXはMac版Senderでは使えません。

DDJ-FLX2 / FLX4 / FLX10（CH 1・2）のMIDI入力に試験対応しています。待機中も試聴を含む曲名・アーティストとフェーダー情報がVJに届きます。音源、XML、パス、画面は共有しません。[詳しい手順と制限](docs/DJ_Mac.txt)

このMac試験版は開発用のアドホック署名です。AppleのDeveloper ID署名・公証がないため、macOSが起動をブロックする場合があります。実際のrekordbox・コントローラーとの組み合わせは未検証です。

## 自分でDJとVJを兼ねる

### WindowsでAutoDeckを使う

**ロードで映像を準備し、DDJ-FLX4のPLAYで再生を始め、縦フェーダーで左右の映像を混ぜます。** rekordboxのローカル曲が対象です。招待コード、DJ Sender、Bridgeの別起動は不要です。

1. rekordboxを左右2デッキ表示にして、曲名が見える状態にします。使用中は最小化しないでください。
2. `Start-VDJ.bat` を開きます。[ソース版](#ソースから実行する)では初回のみ `setup.bat` を先に実行します。黒いウィンドウを開いたまま、[操作画面](http://127.0.0.1:8770/) のMIXERで **縦フェーダー** を確認し、左右を一度ずつ動かします。
3. 曲をロードし、DJ LOADでデッキ番号・曲名・登録先を確認します。**PLAY 待ち** が出たら、そのデッキのFLX4本体の **PLAY** を押します。**PLAY 受信済み** に変わったら、左の縦フェーダーでDECK 1、右でDECK 2の映像を調整できます。
4. OBSのブラウザソースに `http://127.0.0.1:8770/output` を設定します。例えば両方の縦フェーダーを上げて、DECK 1が「PLAY 待ち」のままDECK 2だけPLAYを押すと、DECK 2の映像だけが出ます。音声入力はOBSで別途設定します。

**映像の選び方**　手動の割り当てを優先します。自動では曲名とアーティストの完全一致をVJ DBから探し、該当がなければ「BLITZ PULSEの登録映像を参照」が有効な場合にそちらも調べます。候補が1本で利用可能なときだけ割り当てます。部分一致や複数候補なら、DJ LOADで曲を選んで手動で割り当ててください。

**PLAYの動作**　FLX4本体のMIDIを使います。先に縦フェーダーを上げても、rekordbox画面で再生をクリックしても、PLAY待ちは解除されません。再生後はローカル動画とYouTube動画をループします。音源の一時停止には追従せず、同じ曲で再度PLAYを押しても映像は頭に戻りません。曲が変わるとその側だけ次のPLAYを待ちます。

| DJ LOADの表示 | 確認できたこと・次の操作 |
| --- | --- |
| ファイル切替 / ファイル照合 | rekordboxが開いたファイルと左右の表示から曲を判定しました。起動前にロードした曲も照合します |
| 画面照合 | デッキの表示をライブラリと照合しました |
| ロード確認中 | 判定中の側は前曲の映像を外します。長く続く場合は左右の曲名が見えるか確認してください |
| 完全一致なのに映像が出ない | PLAY受信、左右のフェーダー値、HOLD・無音検出、OBSの読み込み状況を確認します。完全一致は登録の照合結果です |

Windowsビルドの `Start-VDJ.bat` は `BLITZ-VJ-ASSIST.exe --auto-decks` を実行します。ソース版の `Start-VDJ.bat` もEXE版と同じ `%LOCALAPPDATA%\BLITZ VJ ASSIST` の設定・DBを使います。別のVJ ASSISTが起動中なら、その操作画面が開きます。モードを変えるときは先にVJ ASSISTを終了してください。

### 通常起動でBridgeを使う

Windowsではrekordboxを開き、VJ用ZIPに入っている `Start-Bridge.bat` と `BLITZ-VJ-ASSIST.exe` を起動します。「1台でVDJ・送受信テスト（外部送信なし）」を選び、「DJに接続」を押します。自分だけで試すときは招待コードもSenderも不要です。

外部DJと交代するイベントでは、自分も1枠使ってSenderから接続し、音量連動の割り当てで「自分（このPC）」を選びます。

## いつもの曲に、いつもの映像を自動で出す

1. **曲を選ぶ**　DJ LOADの曲名を押します。DJ番号とデッキを確認してください。
2. **映像を探す**　ローカル動画、YouTube、ニコニコから候補を選んでPREVIEWで確認します。動画URLが分かるときは「URLを確認」を使えます。
3. **次回も使う**　「VJ DBに保存」を押します。「今回だけ割り当て」は、そのデッキの曲が変わると解除されます。
4. **WindowsのDJから届く再生情報で自動にする**　MIXERの「連動 OFF」を「PLAY 自動MIX」に切り替えます。再生中に保存すると、すぐに本番へ出る場合があります。仕込み中は連動OFFにしてください。**AutoDeckでFLX4のPLAYを使うときは「縦フェーダー」のままにします。**

「PLAY 自動MIX」では手で割り当てた動画を優先します。保存済みの候補は曲名・アーティストの空白を除いて照合し、完全一致を優先します。それぞれの先頭5文字で照合した場合も、候補が1本に絞れれば使います。複数残る場合は自分で選びます。BLITZ PULSEの保存先が見つかるPCでは「BLITZ PULSEの登録映像を参照」で元の登録を読み取り専用で使えます。

### 2曲の映像を混ぜる

本番前に左右の縦フェーダーと横フェーダーを一度ずつ動かします。両方のデッキに映像を割り当て、再生して、フェーダーに合わせて2本が混ざるか確認します。**「—」は未受信、0は閉じた位置**です。

| コントローラー | 対応範囲 |
| --- | --- |
| DDJ-FLX4 / FLX2 | CH 1・2の縦と横フェーダー。FLX2は模擬信号で確認 |
| DDJ-FLX10 | CH 1・2の縦と横、A / THRU / Bの割り当てを試験対応。CH 3・4は対象外 |
| その他のMIDI機器 | Windows版のVJ用ZIPの `Setup-MIDI.bat` で3本のフェーダーを学習可能 |

FLX10は音を出す前にCH 1・2の割り当てを一度切り替えて戻し、Senderの表示を確認してください。THRUのチャンネルには横フェーダーが効きません。VJ側の `A*` と `B*` は未受信時の仮の割り当てです。実機は未検証です。表示が合わなければ「縦フェーダー」を選んでください。[MIDIの詳細](docs/VJ_ASSIST.md#フェーダーの確認windows)

## 本番DJ以外の音も入るとき

SYNCROOMの受信音には複数のメンバーが含まれます。**本番DJの選択だけでは音量は変わりません。**

1. DJ LINEUPの「SYNCROOM 音量連動」で「ポートを準備」を押します。
2. SYNCROOMの「設定」→「全般」でMIDIコントロールを有効にし、MIDI INを `VJ ASSIST Receive`、MIDI OUTを `--` にします。
3. 各DJにSYNCROOMのメンバー番号を割り当て、「適用して連動 ON」を押します。自分も演奏する場合は「自分（このPC）」を選び、必要なら「自分のモニター音量も連動する」を有効にします。

例えば **DJ 1が相手、DJ 6が自分** なら、相手の表示番号が1のときだけ「DJ 1 → メンバー 1」「DJ 6 → 自分（このPC）」です。未割り当てのメンバーはそのまま聞こえます。入退室後は番号を再確認してください。連動をOFFにしても最後の音量は残ります。

## 困ったとき

| 症状 | 最初に見るところ |
| --- | --- |
| 操作画面が開かない | WindowsはEXEの黒い画面、Macは起動ウィンドウのメッセージを確認。先に起動したソース版があれば同時起動はできません |
| 曲名が前のまま・デッキ未確定 | rekordboxを左右2デッキ表示にし、Senderの自動照合と左右の設定を確認。急ぐときは「曲を指定」か「デッキを指定」 |
| 曲名は出るが映像が変わらない | [AutoDeck](#自分でdjとvjを兼ねる)なら「縦フェーダー」と「PLAY 受信済み」、遠隔なら本番DJと「PLAY 自動MIX」を確認。HOLD、映像の割り当て、フェーダー値も確認 |
| OBSだけ読み込みが続く | PREVIEWとOBSは別々に動画を再生します。まずローカル動画で出力を確認し、必要ならOBSの該当ブラウザソースだけを再読み込み。動画が先頭に戻ることがあります |
| 新しい招待でつながらない | 同じ枠の二重接続、古いコード、VJ側のcloudflaredを確認。全員未接続で15分経ったときも再発行 |

Windowsの再生情報取得はrekordbox 7.2.18 / 7.3.0向けです。PLAYは位置の動きから推定します。MASTERや再生位置の取得には管理者権限が必要な場合があります。6系はローカル曲のLOADのみ試験対応で、配信曲やPLAY 自動MIXは対象外です。

## 更新・開発・ライセンス

### Mac版VJ本体をビルドする

GitHub Actionsの「Mac VJ ASSIST」で実行できます。Mac上でビルドする場合はXcodeのSwiftコンパイラ、macOS 14以降のSDK、Tkを含むPython 3.11の新しい仮想環境を使います。

```sh
python -m pip install --only-binary=:all: -r requirements-mac-vj.txt
python scripts/package_mac_dj.py --vj
```

### Mac版DJ Senderをビルドする

GitHub Actions の「Mac DJ Sender」から手動実行できます。Apple Silicon版とIntel版を別々のMac上でビルドし、展開したアプリの起動と暗号化したローカル送受信を検査します。自分のMacでは、XcodeのSwiftコンパイラとmacOS 14以降のSDK、Tkを含むPython 3.11で次を実行します。

```sh
python3.11 -m venv .venv-mac
.venv-mac/bin/python -m pip install --only-binary=:all: -r requirements-mac-dj.txt
.venv-mac/bin/python scripts/package_mac_dj.py
```

出力先は `dist/BLITZ-VJ-ASSIST-DJ-Sender-macOS-AppleSilicon.zip` または `dist/BLITZ-VJ-ASSIST-DJ-Sender-macOS-Intel.zip` です。

### Windows版の保存先と更新

エクスプローラーのアドレス欄に `%LOCALAPPDATA%\BLITZ VJ ASSIST` を貼り付けると設定とデータを開けます。曲と映像の登録は `data/assist-v1.sqlite3` にあります。動画ファイルは指定したフォルダに残ります。

- **更新する**　VJ ASSISTとBridgeを終了してから保存先をバックアップし、新しいZIPを別のフォルダに展開します。新しいEXEを起動し、OBSのブラウザソースを再読み込みしてください。
- **ソース版から移行する**　初回起動の前にソース版を終了し、上記の保存先を新しく作って、元の `data` フォルダを中にコピーします。すでにEXE版を使っている場合は上書きに注意してください。ソース版の設定やDBは自動で移行されません。

### ソースから実行する

[ソースZIP](https://github.com/ArkonBlitz/BLITZ-VJ-ASSIST/archive/refs/heads/main.zip) を展開して [Python 3.11の64ビット版](https://www.python.org/downloads/windows/) で `setup.bat` を実行します。[AutoDeck](#自分でdjとvjを兼ねる)は `Start-VDJ.bat`、通常起動は `start_assist.bat` を使います。通常起動の1台接続には `start_bridge.bat`、MIDI学習には `setup_assist_midi.bat` を使います。

開発用のPowerShellではセットアップ後に次のコマンドを使えます。ブラウザ側のテストにはNode.jsが必要です。

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
node --test tests/test_assist_output.mjs tests/test_assist_preview.mjs
```

Senderをソースから動かす場合は `start_sender.bat` を使います。配布用ZIPを自分で作る場合は次を実行します。

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\scripts\package_assist_vj.ps1
.\scripts\package_assist_dj.ps1
```

出力先は `dist/BLITZ-VJ-ASSIST-Windows.zip` と `dist/BLITZ-VJ-ASSIST-DJ-Sender-Windows.zip` です。コマンド版の `start_assist_dj.bat` は別途Bridgeを使います。

通常のローカル照合にAPIキーは不要です。YouTube Data API検索を使う場合だけ、自分のキーを `.env` の `YOUTUBE_API_KEY` に設定してください。外部動画は埋め込みの可否や通信状態によって再生できない場合があります。音楽・映像は利用許諾の範囲内で使い、外部サービスの利用条件を確認してください。

[GPL v3](LICENSE)　・　[第三者コンポーネントと外部サービス](THIRD_PARTY_NOTICES.md)　・　[音声指紋・LIVE FX・詳細設定](docs/VJ_ASSIST.md)
