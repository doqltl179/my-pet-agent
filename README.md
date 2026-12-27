# my-pet-agent

내 PC 활동을 살피고 먼저 말을 거는 상시 동작 데스크톱 펫입니다.

> **현재 상태: 대화 시제품.** 이름을 부르면 목소리와 말풍선으로 대답합니다. 활동을 살피거나 먼저 말을 거는 기능은 아직 없습니다.

## 목표

- 한가할 때 그동안의 활동을 바탕으로 할 일을 제안합니다.
- 게임이나 유튜브 시간이 지나치면 알려 줍니다.
- 심심할 때 대화 상대가 되어 줍니다.
- 시키지 않아도 상황을 보고 스스로 말을 겁니다.

## 준비물

- Windows 11과 마이크, 스피커
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Claude Code](https://code.claude.com/docs/en/setup)와 Claude 구독. 대답은 각자 로그인한 구독으로 만들고, API 키는 쓰지 않습니다.
- 목소리를 내려면 NVIDIA 그래픽카드. 말할 때는 그래픽 메모리 약 3.5GB, 목소리를 새로 만들 때는 약 5GB가 비어 있어야 합니다. 없으면 말풍선으로만 대답합니다.
- 디스크 약 11GB. 목소리를 새로 만들면 약 4.5GB가 더 필요합니다.

## 설치와 실행

```powershell
claude auth login
```

```powershell
git clone https://github.com/doqltl179/my-pet-agent.git
```

```powershell
cd my-pet-agent
```

```powershell
uv run my-pet-agent
```

처음 실행하면 프로그램(터미널에 표시)과 음성 모델(펫의 말풍선에 표시)을 내려받느라 오래 걸립니다. 다음부터는 20초쯤 뒤에 준비됩니다.

프로그램을 내려받다가 시간 초과(`timeout`) 오류로 멈추면, 기다리는 시간을 늘리고 `uv run my-pet-agent`를 다시 실행합니다.

```powershell
$env:UV_HTTP_TIMEOUT = '300'
```

## 사용법

- "모모야, 오늘 무슨 요일이야?"처럼 이름을 넣어 부릅니다. 이름만 불러도 됩니다. 일본어로는 "モモちゃん、今日は何曜日？"처럼 부릅니다.
- 대답이 끝나거나 이름만 부른 뒤 8초 안에 이어서 말하면 이름을 다시 부르지 않아도 됩니다.
- 펫을 끌면 자리를 옮길 수 있습니다.
- 펫이나 작업 표시줄 알림 영역의 아이콘을 오른쪽 클릭하면 설정, 듣기 끄기, 종료가 나옵니다.

### 대화 언어

한국어와 일본어를 알아듣고, 부른 말의 언어로 대답합니다. "모모!"나 "응"처럼 짧은 말은 두 언어가 비슷하게 들려서 직전까지 쓰던 언어를 따릅니다. 처음 켰을 때는 한국어입니다.

한 언어만 쓴다면 설정의 "대화 언어"에서 고정하세요. 짧은 말도 그 언어로 알아듣습니다.

아래는 합성 음성으로 잰 결과입니다. "부르는 말에 맞추기"는 한국어로 이야기하던 중에 잰 값입니다.

| 설정 | 한국어로 부르기 | 일본어로 부르기 | 여섯 글자 이상에서 언어를 맞힘 |
|---|---|---|---|
| 부르는 말에 맞추기 | 48번 중 43번 | 70번 중 64번 | 156번 중 153번 |
| 한국어만 | 48번 중 41번 | - | - |
| 일본어만 | - | 70번 중 68번 | - |

이름을 부르지 않은 말 138번과, 일본어에서 우연히 "もも"로 들리는 말("でももう遅いよ" 같은 문장) 52번에는 한 번도 대답하지 않았습니다. 다만 "나 모모 봤어"나 "그건 모모"처럼 이름이 문장 맨 앞 가까이나 맨 끝에 나오면 부른 것으로 알아듣습니다. 일본어의 "桃"(복숭아)로 시작하는 말이나 "부모 모임"처럼 비슷하게 들리는 말도 그럴 수 있습니다.

### 목소리 바꾸기

설정에서 원하는 목소리를 글로 적으면 새로 만들어 줍니다. 들어 보고 마음에 들면 이름을 붙여 적용합니다. 같은 설명으로도 만들 때마다 조금씩 달라집니다.

## 개인정보

- 마이크 소리는 PC 안에서만 글자로 바꾸고, 소리와 글자 모두 저장하지 않습니다.
- 펫이 Claude로 보내는 것은 펫을 부른 문장, 대답이 끝나거나 이름만 부른 뒤 8초 안에 시작한 말, 새 목소리의 설명, 현재 시각입니다. 그 8초 동안은 다른 사람에게 한 말도 함께 갈 수 있습니다.
- Claude Code는 여기에 계정 이메일, 작업 폴더 경로(Windows 사용자 이름이 들어 있습니다), Windows 버전, 기기·계정·세션 ID를 자동으로 붙입니다.
- 설정과 만든 목소리는 `사용자 폴더\.my-pet-agent`에 둡니다.

## 알려진 한계

- 합성 음성으로만 시험했습니다. 실제 마이크와 사람 목소리로는 부름을 놓치거나 잘못 알아들을 수 있습니다.
- 펫이 말하는 동안에는 듣지 않습니다.
- 한국어와 일본어로만 대화합니다. 펫의 안내 글과 설정은 한국어입니다.

## 개발

```powershell
uv run pytest
```

```powershell
uv run ruff check
```

이 저장소는 [agentkit](https://github.com/doqltl179/ai-agents)의 규칙과 절차를 따릅니다. AI 도구는 저장소 루트에서 시작하면 `AGENTS.md`를 읽습니다.

## 라이선스

[MIT](LICENSE). 음성 모델은 처음 실행할 때 따로 내려받으며 각자의 라이선스를 따릅니다: [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base), [sherpa-onnx 한국어 음성 인식](https://huggingface.co/k2-fsa/sherpa-onnx-zipformer-korean-2024-06-24), FunAudioLLM의 [SenseVoiceSmall](https://huggingface.co/FunAudioLLM/SenseVoiceSmall)([sherpa-onnx용 변환본](https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17), [FunASR 모델 라이선스](https://github.com/modelscope/FunASR/blob/main/MODEL_LICENSE)), [Silero VAD](https://github.com/snakers4/silero-vad).
