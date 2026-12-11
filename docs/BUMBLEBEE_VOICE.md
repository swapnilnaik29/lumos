# LUMOS — Bumblebee Conversational Voice Agent

## 1. Architecture Overview
- **Mobile (`app/`)**:
  - Offline local wake-word detection (`WakeWordService` using on-device `speech_to_text`, matching `Bumblebee`). Zero audio is transmitted to the backend during standby.
  - Strict half-duplex `VoiceSessionManager` with `AudioRecorder` (echo cancellation + noise suppression + auto-gain), RMS/dB Voice Activity Detection (1000 ms silence timeout), `AudioSession` interruption handling, and `AudioPlayer` TTS playback.
  - Android foreground service (`FOREGROUND_SERVICE_MICROPHONE`) with persistent notification keeps local wake-word detection alive when backgrounded or locked.
- **Backend (`backend/`)**:
  - **Voice Pipeline (`app/voice/`)**:
    - `stt_service.py`: Sarvam `saaras:v4` (`POST https://api.sarvam.ai/speech-to-text`, `mode=transcribe`) supporting English, Hindi, and English-Hindi code-mixed speech.
    - `conversation_service.py`: Sarvam Token Factory (`https://api.sarvam.ai/v2`, OpenAI-compatible SDK, `DEEPSEEK_MODEL=deepseekv4.1-flash-1017`) with static cached Bumblebee persona prompt, separate dynamic user context, and MCP tool calling.
    - `tts_service.py`: Sarvam `bulbul:v4-flash` (`POST https://api.sarvam.ai/text-to-speech`, `speaker=shubh_enhi_ads`) returning base64 WAV audio and a lightweight amplitude envelope.
    - `voice_session.py`: Strict half-duplex state machine (`IDLE -> WAKE_DETECTED -> LISTENING -> PROCESSING_STT -> THINKING -> EXECUTING_TOOL -> SPEAKING -> SESSION_END`) broadcasting `orb_state` events to Pygame.
  - **Local MCP Server (`app/mcp/`)**:
    - `MCPServer` (FastMCP) mounted at `/mcp` (`http://127.0.0.1:8000/mcp`) exposing 27 real LUMOS tools backed by SQLite, `SessionFocusEngine`, analytics, and WebSocket display sync.

## 2. Environment Setup (`backend/.env`)
Copy `backend/.env.example` to `backend/.env` and set `SARVAM_API_KEY`. Never commit `.env` or place provider keys in Flutter or Pygame.

## 3. MCP Tools
- **Alarms**: `create_alarm`, `get_alarms`, `update_alarm`, `delete_alarm`
- **Reminders**: `create_reminder`, `get_reminders`, `update_reminder`, `delete_reminder`
- **To-Do**: `add_todo`, `get_todos`, `remove_todo`, `mark_todo_complete`, `update_todo`
- **Study Sessions**: `start_study_session`, `stop_study_session`, `get_current_study_session`, `get_study_analytics`
- **Pomodoro**: `start_pomodoro`, `pause_pomodoro`, `resume_pomodoro`, `stop_pomodoro`, `get_pomodoro_status`
- **Posture & Attention**: `get_current_posture_status`, `get_posture_analytics`, `get_posture_history`, `get_attention_analytics`
- **UI Navigation**: `navigate_ui(page, action)`

## 4. Voice Endpoints
- `GET /api/v1/voice/status`
- `POST /api/v1/voice/wake`
- `POST /api/v1/voice/utterance`
- `POST /api/v1/voice/text`
- `POST /api/v1/voice/playback_done`
- `POST /api/v1/voice/end`
- `WS /ws/voice`

## 5. Android & iOS Background Notes
- **Android**: Uses `flutter_foreground_task` with `FOREGROUND_SERVICE_MICROPHONE` and `POST_NOTIFICATIONS` / `WAKE_LOCK`. Disable battery optimization for LUMOS on aggressive OEMs (Samsung/Xiaomi) for uninterrupted locked-screen listening.
- **iOS**: `Info.plist` declares `NSMicrophoneUsageDescription`, `NSSpeechRecognitionUsageDescription`, and `UIBackgroundModes` (`audio`). Note that iOS suspends third-party `SFSpeechRecognizer` / microphone capture when the screen is locked unless an active audio session is already running; the compliant alternative on iOS is foreground wake listening + manual tap-to-talk from the app or Lock Screen/Control Center shortcut when locked.

## 6. Startup Commands
- Backend + MCP: `cd backend && uvicorn app.main:app --host 0.0.0.0 --port 8000`
- Camera Publisher: `cd laptop_camera && python camera_publisher.py`
- Pygame Display: `cd pygame_app && python -m lumos.main --windowed`
- Flutter App: `cd app && flutter run`
