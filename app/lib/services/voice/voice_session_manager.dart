import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:audio_session/audio_session.dart';
import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:flutter_foreground_task/flutter_foreground_task.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:permission_handler/permission_handler.dart';
import 'package:record/record.dart';

import '../lumos_api_service.dart';
import 'sound_effects.dart';
import 'wake_word_service.dart';

@pragma('vm:entry-point')
void startBumblebeeForegroundCallback() {
  FlutterForegroundTask.setTaskHandler(_BumblebeeTaskHandler());
}

class _BumblebeeTaskHandler extends TaskHandler {
  @override
  Future<void> onStart(DateTime timestamp, TaskStarter starter) async {}

  @override
  void onRepeatEvent(DateTime timestamp) {
    FlutterForegroundTask.sendDataToMain('keepalive');
  }

  @override
  Future<void> onDestroy(DateTime timestamp, bool isTimeout) async {}
}

enum BumblebeeVoiceState {
  idle,
  wakeDetected,
  listening,
  processingStt,
  thinking,
  executingTool,
  speaking,
  sessionEnd,
}

/// Manages Bumblebee local wake-word, Android foreground service,
/// VAD-based half-duplex audio capture, and TTS speaker playback.
class VoiceSessionManager extends ChangeNotifier {
  final LumosApiService api;
  final WakeWordService _wakeWord = WakeWordService();
  final AudioRecorder _recorder = AudioRecorder();
  final AudioPlayer _player = AudioPlayer();

  BumblebeeVoiceState _state = BumblebeeVoiceState.idle;
  BumblebeeVoiceState get state => _state;

  bool _wakeEnabled = false;
  bool get wakeEnabled => _wakeEnabled;

  String? _sessionId;
  String? get sessionId => _sessionId;

  String _lastTranscript = '';
  String get lastTranscript => _lastTranscript;

  String _lastReply = '';
  String get lastReply => _lastReply;

  String? _errorMessage;
  String? get errorMessage => _errorMessage;

  double _micLevel = 0.0;
  double get micLevel => _micLevel;

  // Loud & near voice only; 2s silence to stop
  int silenceTimeoutMs = 2000;
  double speechThresholdDb = -12.0;
  double _noiseFloorDb = -42.0;
  double _activeSpeechThreshold = -12.0;
  final List<double> _calibrationSamples = [];

  Timer? _vadTimer;
  Timer? _maxUtteranceTimer;
  Timer? _sessionIdleTimer;
  StreamSubscription? _audioInterruptionSub;
  StreamSubscription? _playerCompleteSub;

  DateTime? _utteranceStartedAt;
  DateTime? _lastSpeechDetectedAt;
  bool _heardSpeechInUtterance = false;
  int _consecutiveSpeechFrames = 0;
  bool _isFinalizingUtterance = false;
  bool _endAfterPlayback = false;
  String _lastObservedMode = 'normal';
  bool _disposed = false;
  String? _currentRecordingPath;

  VoiceSessionManager({required this.api}) {
    _playerCompleteSub = _player.onPlayerComplete.listen((_) {
      _handlePlaybackFinished();
    });
    api.addListener(_onApiStateChanged);
  }

  void _onApiStateChanged() {
    if (_disposed) return;
    final mode = (api.snapshot?['mode'] as String?) ?? 'normal';
    final enteredStudy =
        (mode == 'study' || mode == 'break') && _lastObservedMode == 'normal';
    _lastObservedMode = mode;
    if (enteredStudy) {
      // Stop Bumblebee when study session starts; user can still say "Bumblebee" to wake it
      if (_state == BumblebeeVoiceState.speaking ||
          _state == BumblebeeVoiceState.thinking ||
          _state == BumblebeeVoiceState.processingStt) {
        _endAfterPlayback = true;
      } else if (isActive) {
        cancelSession();
      }
    }
  }

  bool get isActive =>
      _state != BumblebeeVoiceState.idle && _state != BumblebeeVoiceState.sessionEnd;

  String get stateLabel {
    switch (_state) {
      case BumblebeeVoiceState.idle:
        return _wakeEnabled ? 'Say "Bumblebee"' : 'Bumblebee Off';
      case BumblebeeVoiceState.wakeDetected:
        return 'Bumblebee Ready';
      case BumblebeeVoiceState.listening:
        return 'Listening...';
      case BumblebeeVoiceState.processingStt:
        return 'Understanding...';
      case BumblebeeVoiceState.thinking:
        return 'Thinking...';
      case BumblebeeVoiceState.executingTool:
        return 'Working...';
      case BumblebeeVoiceState.speaking:
        return 'Speaking...';
      case BumblebeeVoiceState.sessionEnd:
        return 'Ending...';
    }
  }

  void _setState(BumblebeeVoiceState next) {
    if (_disposed) return;
    _state = next;
    notifyListeners();
  }

  Future<bool> ensurePermissions() async {
    final mic = await Permission.microphone.request();
    if (!mic.isGranted) {
      _errorMessage = 'Microphone permission is required for Bumblebee.';
      notifyListeners();
      return false;
    }
    if (!kIsWeb && Platform.isAndroid) {
      await Permission.notification.request();
    }
    _errorMessage = null;
    notifyListeners();
    return true;
  }

  Future<void> _configureAudioSession() async {
    try {
      final session = await AudioSession.instance;
      await session.configure(const AudioSessionConfiguration.speech());
      await _audioInterruptionSub?.cancel();
      _audioInterruptionSub = session.interruptionEventStream.listen((event) {
        if (event.begin) {
          // Pause/cancel active voice turn on incoming phone call or audio focus loss
          cancelSession();
        }
      });
    } catch (_) {}
  }

  Future<void> _initAndStartForegroundService() async {
    if (kIsWeb || !Platform.isAndroid) return;
    FlutterForegroundTask.init(
      androidNotificationOptions: AndroidNotificationOptions(
        channelId: 'bumblebee_silent_v2',
        channelName: 'Bumblebee Wake Listener',
        channelDescription: 'Silent wake-word standby for LUMOS.',
        channelImportance: NotificationChannelImportance.MIN,
        priority: NotificationPriority.MIN,
        enableVibration: false,
        playSound: false,
      ),
      iosNotificationOptions: const IOSNotificationOptions(
        showNotification: false,
        playSound: false,
      ),
      foregroundTaskOptions: ForegroundTaskOptions(
        eventAction: ForegroundTaskEventAction.nothing(),
        autoRunOnBoot: false,
        allowWakeLock: false,
        allowWifiLock: false,
      ),
    );
    final running = await FlutterForegroundTask.isRunningService;
    if (!running) {
      await FlutterForegroundTask.startService(
        serviceId: 256,
        notificationTitle: 'LUMOS Bumblebee',
        notificationText: 'Say "Bumblebee" to talk',
        callback: startBumblebeeForegroundCallback,
      );
    }
  }

  Future<void> cleanupOnExit() async {
    await _wakeWord.stop();
    await _stopForegroundService();
  }

  Future<void> _stopForegroundService() async {
    if (kIsWeb || !Platform.isAndroid) return;
    try {
      if (await FlutterForegroundTask.isRunningService) {
        await FlutterForegroundTask.stopService();
      }
    } catch (_) {}
  }

  /// Auto-enable local wake-word listening on app startup.
  Future<void> initWakeWordOnStartup() async {
    if (_wakeEnabled || _disposed) return;
    await setWakeWordEnabled(true);
  }

  /// Enable or disable background local wake-word listening.
  Future<void> setWakeWordEnabled(bool enabled) async {
    if (enabled) {
      final ok = await ensurePermissions();
      if (!ok) return;
      final started = await _wakeWord.start(onWakeDetected: activateFromWakeWord);
      _wakeEnabled = started;
      if (!started) {
        _errorMessage = _wakeWord.lastError ?? 'Wake word unavailable on this device.';
      } else {
        _errorMessage = null;
        // Start foreground service in background without blocking wake word or popping dialogs
        _initAndStartForegroundService().catchError((_) {});
      }
    } else {
      _wakeEnabled = false;
      await _wakeWord.stop();
      await _stopForegroundService();
      if (isActive) {
        await cancelSession();
      }
    }
    notifyListeners();
  }

  /// Triggered either by local "Bumblebee" wake word or manual mic tap.
  Future<void> activateFromWakeWord() async {
    if (isActive) return;
    final ok = await ensurePermissions();
    if (!ok) return;

    await _wakeWord.suspend();
    await _configureAudioSession();
    _errorMessage = null;
    _setState(BumblebeeVoiceState.wakeDetected);

    // Play Bumblebee activation chime before opening the microphone
    try {
      await _player.setReleaseMode(ReleaseMode.release);
      await _player.play(BytesSource(SoundEffects.chimeWav()));
      await Future.delayed(const Duration(milliseconds: 230));
    } catch (_) {}

    try {
      final resp = await http
          .post(
            Uri.parse('${api.baseUrl}/api/v1/voice/wake'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'device_id': 'mobile-app'}),
          )
          .timeout(const Duration(seconds: 6));
      if (resp.statusCode == 200) {
        final data = jsonDecode(resp.body) as Map<String, dynamic>;
        _sessionId = data['session_id'] as String?;
      } else {
        _errorMessage = 'Voice wake failed (${resp.statusCode}).';
        await cancelSession();
        return;
      }
    } catch (_) {
      // Backend unreachable; report cleanly and restore wake word
      _errorMessage = 'Cannot reach LUMOS backend.';
      await cancelSession();
      return;
    }

    await _startListeningTurn();
  }

  Future<void> _startListeningTurn() async {
    if (_disposed) return;
    // Strict half-duplex: ensure TTS player is stopped before opening mic
    try {
      await _player.stop();
    } catch (_) {}

    _setState(BumblebeeVoiceState.listening);
    _heardSpeechInUtterance = false;
    _consecutiveSpeechFrames = 0;
    _calibrationSamples.clear();
    _noiseFloorDb = -42.0;
    _isFinalizingUtterance = false;
    _utteranceStartedAt = DateTime.now();
    _lastSpeechDetectedAt = DateTime.now();

    final tmpDir = await getTemporaryDirectory();
    _currentRecordingPath =
        '${tmpDir.path}/bumblebee_turn_${DateTime.now().millisecondsSinceEpoch}.wav';

    try {
      await _recorder.start(
        const RecordConfig(
          encoder: AudioEncoder.wav,
          sampleRate: 16000,
          numChannels: 1,
          echoCancel: true,
          noiseSuppress: true,
          autoGain: false,
        ),
        path: _currentRecordingPath!,
      );
    } catch (e) {
      _errorMessage = 'Microphone start failed: $e';
      await cancelSession();
      return;
    }

    _vadTimer?.cancel();
    _vadTimer = Timer.periodic(const Duration(milliseconds: 80), (_) => _pollVad());

    _maxUtteranceTimer?.cancel();
    _maxUtteranceTimer = Timer(const Duration(seconds: 20), () {
      if (_heardSpeechInUtterance) {
        _finalizeUtterance();
      } else {
        cancelSession();
      }
    });
  }

  Future<void> _pollVad() async {
    if (_state != BumblebeeVoiceState.listening || _isFinalizingUtterance) return;
    try {
      final amp = await _recorder.getAmplitude();
      final db = amp.current;
      _micLevel = ((db + 60.0) / 60.0).clamp(0.0, 1.0);
      notifyListeners();

      final now = DateTime.now();

      // Calibrate ambient noise floor over the first ~400ms (5 frames)
      if (_calibrationSamples.length < 5) {
        _calibrationSamples.add(db);
        final avg = _calibrationSamples.reduce((a, b) => a + b) /
            _calibrationSamples.length;
        _noiseFloorDb = avg;
        return;
      }

      // Dynamic speech threshold: reasonably loud & near voice only (>= -12 dB and 15 dB above room noise)
      _activeSpeechThreshold =
          (_noiseFloorDb + 15.0).clamp(speechThresholdDb, -4.0);

      if (db >= _activeSpeechThreshold) {
        _consecutiveSpeechFrames++;
        final needed = _heardSpeechInUtterance ? 2 : 3;
        if (_consecutiveSpeechFrames >= needed) {
          _heardSpeechInUtterance = true;
          _lastSpeechDetectedAt = now;
        }
      } else {
        _consecutiveSpeechFrames = 0;
        // Slowly adapt noise floor downward if room gets quieter
        if (!_heardSpeechInUtterance) {
          _noiseFloorDb = (_noiseFloorDb * 0.85) + (db * 0.15);
        }
        // Wait 2 seconds of complete silence / only low voices before stopping
        if (_heardSpeechInUtterance && _lastSpeechDetectedAt != null) {
          final silenceMs = now.difference(_lastSpeechDetectedAt!).inMilliseconds;
          if (silenceMs >= silenceTimeoutMs) {
            await _finalizeUtterance();
          }
        } else if (!_heardSpeechInUtterance && _utteranceStartedAt != null) {
          // Only silence or low background noise for 3 seconds -> turn off Bumblebee
          if (now.difference(_utteranceStartedAt!).inMilliseconds >= 3000) {
            await cancelSession();
          }
        }
      }
    } catch (_) {}
  }

  Future<void> stopListeningAndSendNow() async {
    if (_state == BumblebeeVoiceState.listening) {
      await _finalizeUtterance();
    }
  }

  Future<void> _finalizeUtterance() async {
    if (_isFinalizingUtterance || _state != BumblebeeVoiceState.listening) return;
    _isFinalizingUtterance = true;
    _vadTimer?.cancel();
    _maxUtteranceTimer?.cancel();
    _micLevel = 0.0;

    String? path;
    try {
      path = await _recorder.stop();
    } catch (_) {}
    path ??= _currentRecordingPath;

    if (path == null || !File(path).existsSync()) {
      await cancelSession();
      return;
    }

    // Strict half-duplex: mic is closed before network upload / STT / THINKING
    _setState(BumblebeeVoiceState.processingStt);

    try {
      final req = http.MultipartRequest(
        'POST',
        Uri.parse('${api.baseUrl}/api/v1/voice/utterance'),
      );
      if (_sessionId != null) {
        req.fields['session_id'] = _sessionId!;
      }
      req.files.add(await http.MultipartFile.fromPath('audio', path));

      _setState(BumblebeeVoiceState.thinking);
      final streamed = await req.send().timeout(const Duration(seconds: 30));
      final bodyStr = await streamed.stream.bytesToString();
      try {
        File(path).deleteSync();
      } catch (_) {}

      if (streamed.statusCode != 200) {
        _errorMessage = 'Voice request failed (${streamed.statusCode})';
        await cancelSession();
        return;
      }

      final data = jsonDecode(bodyStr) as Map<String, dynamic>;
      if (data['error'] != null) {
        _errorMessage = data['error'].toString();
        await cancelSession();
        return;
      }

      if (data['empty'] == true) {
        // User did not speak anything -> turn off Bumblebee cleanly and return to wake-word standby
        await cancelSession();
        return;
      }

      _sessionId = data['session_id'] as String? ?? _sessionId;
      _lastTranscript = data['transcript'] as String? ?? '';
      _lastReply = data['response_text'] as String? ?? '';
      final lowerTx = _lastTranscript.toLowerCase();
      final isBye = RegExp(
        r"\b(bye|goodbye|good bye|see you|exit|turn off|go to sleep|that's all|nothing else)\b",
      ).hasMatch(lowerTx);
      final modeNow = (api.snapshot?['mode'] as String?) ?? 'normal';
      _endAfterPlayback = (data['end_conversation'] == true) ||
          isBye ||
          modeNow == 'study' ||
          modeNow == 'break';
      final audioB64 = data['audio_base64'] as String? ?? '';

      if (audioB64.isNotEmpty) {
        await _playTtsResponse(audioB64);
      } else {
        await _handlePlaybackFinished();
      }
    } catch (e) {
      _errorMessage = 'Voice error: $e';
      await cancelSession();
    }
  }

  Future<void> _playTtsResponse(String audioBase64) async {
    _setState(BumblebeeVoiceState.speaking);
    try {
      final bytes = base64Decode(audioBase64);
      await _player.play(BytesSource(bytes));
    } catch (_) {
      await _handlePlaybackFinished();
    }
  }

  Future<void> _handlePlaybackFinished() async {
    if (_state != BumblebeeVoiceState.speaking && _state != BumblebeeVoiceState.thinking) {
      return;
    }
    final shouldEnd = _endAfterPlayback;
    _endAfterPlayback = false;
    try {
      await http
          .post(
            Uri.parse('${api.baseUrl}/api/v1/voice/playback_done'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({
              'session_id': _sessionId,
              'continue_listening': !shouldEnd,
            }),
          )
          .timeout(const Duration(seconds: 5));
    } catch (_) {}

    if (shouldEnd) {
      await cancelSession();
    } else {
      // Resume listening for follow-up turn
      await _startListeningTurn();
    }
  }

  Future<void> cancelSession() async {
    _vadTimer?.cancel();
    _maxUtteranceTimer?.cancel();
    _sessionIdleTimer?.cancel();
    _isFinalizingUtterance = false;
    _endAfterPlayback = false;
    _micLevel = 0.0;
    _setState(BumblebeeVoiceState.sessionEnd);

    try {
      if (await _recorder.isRecording()) {
        await _recorder.stop();
      }
    } catch (_) {}
    try {
      await _player.stop();
    } catch (_) {}

    if (_sessionId != null) {
      final sid = _sessionId;
      _sessionId = null;
      http
          .post(
            Uri.parse('${api.baseUrl}/api/v1/voice/end'),
            headers: {'Content-Type': 'application/json'},
            body: jsonEncode({'session_id': sid}),
          )
          .timeout(const Duration(seconds: 4))
          .catchError((_) => http.Response('', 500));
    }

    _setState(BumblebeeVoiceState.idle);
    if (_wakeEnabled) {
      await _wakeWord.resume();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    api.removeListener(_onApiStateChanged);
    _vadTimer?.cancel();
    _maxUtteranceTimer?.cancel();
    _sessionIdleTimer?.cancel();
    _audioInterruptionSub?.cancel();
    _playerCompleteSub?.cancel();
    _wakeWord.dispose();
    _recorder.dispose();
    _player.dispose();
    super.dispose();
  }
}
