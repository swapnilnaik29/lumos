import 'dart:async';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:speech_to_text/speech_recognition_error.dart';
import 'package:speech_to_text/speech_recognition_result.dart';
import 'package:speech_to_text/speech_to_text.dart';

/// Wake-word listener for "Bumblebee".
///
/// Never streams audio to the LUMOS backend during standby.
/// Suspends automatically while an active voice conversation is running.
class WakeWordService {
  static const _audioChannel = MethodChannel('lumos/audio_control');
  final SpeechToText _stt = SpeechToText();
  bool _initialized = false;
  bool _enabled = false;
  bool _suspended = false;
  bool _listening = false;
  bool _preferOnDevice = true;
  int _onDeviceErrors = 0;
  String? _lastError;
  Timer? _restartTimer;
  Timer? _watchdogTimer;
  VoidCallback? _onWakeDetected;

  bool get isEnabled => _enabled;
  bool get isListening => _listening;
  bool get isInitialized => _initialized;
  String? get lastError => _lastError;

  Future<bool> initialize() async {
    if (_initialized) return true;
    try {
      _initialized = await _stt.initialize(
        onStatus: _handleStatus,
        onError: _handleError,
      );
      _lastError = _initialized ? null : 'Speech recognizer unavailable';
      return _initialized;
    } catch (e) {
      _lastError = 'Speech init error: $e';
      return false;
    }
  }

  Future<bool> start({required VoidCallback onWakeDetected}) async {
    _onWakeDetected = onWakeDetected;
    _enabled = true;
    _suspended = false;
    final ok = await initialize();
    if (!ok) {
      _enabled = false;
      return false;
    }
    _startWatchdog();
    await _beginListeningCycle();
    return true;
  }

  void _startWatchdog() {
    _watchdogTimer?.cancel();
    _watchdogTimer = Timer.periodic(const Duration(seconds: 5), (_) {
      if (_enabled && !_suspended && !_stt.isListening && !_listening) {
        _beginListeningCycle();
      }
    });
  }

  Future<void> suspend() async {
    _suspended = true;
    _restartTimer?.cancel();
    if (_listening || _stt.isListening) {
      _listening = false;
      await _setBeepMute(true);
      try {
        await _stt.stop();
        await _stt.cancel();
      } catch (_) {}
      Future.delayed(const Duration(milliseconds: 350), () => _setBeepMute(false));
    }
  }

  Future<void> resume() async {
    if (!_enabled) return;
    _suspended = false;
    _scheduleRestart(delayMs: 350);
  }

  Future<void> stop() async {
    _enabled = false;
    _suspended = false;
    _restartTimer?.cancel();
    _watchdogTimer?.cancel();
    _listening = false;
    try {
      await _stt.stop();
      await _stt.cancel();
    } catch (_) {}
    await _setBeepMute(false);
  }

  Future<void> _setBeepMute(bool mute) async {
    if (kIsWeb || !Platform.isAndroid) return;
    try {
      await _audioChannel.invokeMethod('setBeepMute', {'mute': mute});
    } catch (_) {}
  }

  Future<void> _beginListeningCycle() async {
    if (!_enabled || _suspended || !_initialized || _listening) return;
    if (_stt.isListening) return;
    _listening = true;
    await _setBeepMute(true);
    try {
      await _stt.listen(
        onResult: _onSpeechResult,
        listenOptions: SpeechListenOptions(
          onDevice: _preferOnDevice,
          partialResults: true,
          cancelOnError: false,
          listenMode: ListenMode.dictation,
          listenFor: const Duration(seconds: 60),
          pauseFor: const Duration(seconds: 12),
        ),
      );
    } catch (_) {
      _listening = false;
      if (_preferOnDevice) {
        _preferOnDevice = false;
      }
      _scheduleRestart(delayMs: 1500);
    } finally {
      Future.delayed(const Duration(milliseconds: 450), () => _setBeepMute(false));
    }
  }

  void _onSpeechResult(SpeechRecognitionResult result) {
    if (!_enabled || _suspended) return;
    final text = result.recognizedWords.toLowerCase().trim();
    if (_matchesWakeWord(text)) {
      _suspended = true;
      _listening = false;
      _restartTimer?.cancel();
      _stt.stop().catchError((_) {});
      _stt.cancel().catchError((_) {});
      _onWakeDetected?.call();
    }
  }

  bool _matchesWakeWord(String text) {
    if (text.isEmpty) return false;
    return RegExp(r'\bbumb[el]{2}[\s-]*(?:bee|be|bi|b)?\b').hasMatch(text);
  }

  void _handleStatus(String status) {
    if (status == 'notListening' || status == 'done') {
      _listening = false;
      if (_enabled && !_suspended) {
        _scheduleRestart(delayMs: 1200);
      }
    }
  }

  void _handleError(SpeechRecognitionError error) {
    _listening = false;
    _lastError = error.errorMsg;
    if (_preferOnDevice) {
      _onDeviceErrors++;
      if (error.errorMsg.contains('language') ||
          error.errorMsg.contains('not_available') ||
          error.errorMsg.contains('client') ||
          _onDeviceErrors >= 2) {
        _preferOnDevice = false;
      }
    }
    if (error.errorMsg.contains('busy')) {
      _stt.cancel().catchError((_) {});
    }
    if (_enabled && !_suspended) {
      final delay = error.errorMsg.contains('busy')
          ? 2000
          : (error.permanent ? 2500 : 1200);
      _scheduleRestart(delayMs: delay);
    }
  }

  void _scheduleRestart({int delayMs = 1200}) {
    _restartTimer?.cancel();
    if (!_enabled || _suspended) return;
    _restartTimer = Timer(Duration(milliseconds: delayMs), () {
      _beginListeningCycle();
    });
  }

  void dispose() {
    stop();
  }
}
