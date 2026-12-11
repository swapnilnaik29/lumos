import 'dart:async';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';

import '../lumos_api_service.dart';
import 'sound_effects.dart';

/// Plays phone-style alarms (stoppable) and timer-finished beeps on the phone speaker.
class AlarmPlayerService extends ChangeNotifier {
  final LumosApiService api;
  final AudioPlayer _alarmPlayer = AudioPlayer();
  final AudioPlayer _beepPlayer = AudioPlayer();

  Timer? _checkTimer;
  String? _activeAlarmLabel;
  String? _activeAlarmTime;
  String? _lastTriggeredMinuteKey;

  bool _timerBeepActive = false;
  String _lastTimerState = 'idle';
  Timer? _timerAutoReturn;
  bool _disposed = false;

  String? get activeAlarmLabel => _activeAlarmLabel;
  String? get activeAlarmTime => _activeAlarmTime;
  bool get isRinging => _activeAlarmLabel != null;
  bool get isTimerBeeping => _timerBeepActive;

  AlarmPlayerService({required this.api}) {
    _configureAudioContext();
    _checkTimer = Timer.periodic(const Duration(seconds: 2), (_) => _tick());
    api.addListener(_onSnapshotUpdate);
  }

  Future<void> _configureAudioContext() async {
    try {
      await _alarmPlayer.setAudioContext(
        AudioContext(
          android: AudioContextAndroid(
            isSpeakerphoneOn: true,
            stayAwake: true,
            contentType: AndroidContentType.sonification,
            usageType: AndroidUsageType.alarm,
            audioFocus: AndroidAudioFocus.gainTransientMayDuck,
          ),
        ),
      );
    } catch (_) {}
  }

  void _onSnapshotUpdate() {
    if (_disposed) return;
    final tm = (api.snapshot?['desk_timer'] as Map<String, dynamic>?)?['timer']
        as Map<String, dynamic>?;
    final tmState = (tm?['state'] as String?) ?? 'idle';
    if (tmState == 'finished' && _lastTimerState != 'finished') {
      _triggerTimerBeep();
    } else if (tmState == 'idle' && _timerBeepActive) {
      stopTimerBeep();
    }
    _lastTimerState = tmState;
  }

  void _tick() {
    if (_disposed) return;
    _checkAlarms();
  }

  void _checkAlarms() {
    if (isRinging) return;
    final alarms = api.snapshot?['alarms'] as List<dynamic>?;
    if (alarms == null || alarms.isEmpty) return;

    final now = DateTime.now();
    final hhmm =
        '${now.hour.toString().padLeft(2, '0')}:${now.minute.toString().padLeft(2, '0')}';
    final minuteKey = '${now.year}-${now.month}-${now.day} $hhmm';
    if (_lastTriggeredMinuteKey == minuteKey) return;

    const weekdays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    final todayName = weekdays[now.weekday - 1].toLowerCase();

    for (final raw in alarms) {
      if (raw is! Map<String, dynamic>) continue;
      final enabled = raw['enabled'] as bool? ?? false;
      final timeHhmm = (raw['time_hhmm'] as String? ?? '').trim();
      final repeatDays = (raw['repeat_days'] as String? ?? '').trim().toLowerCase();
      if (!enabled || timeHhmm != hhmm) continue;
      if (repeatDays.isNotEmpty && !repeatDays.contains(todayName)) continue;

      _lastTriggeredMinuteKey = minuteKey;
      _startRinging(raw['label'] as String? ?? 'LUMOS Alarm', timeHhmm);
      break;
    }
  }

  Future<void> _startRinging(String label, String timeHhmm) async {
    _activeAlarmLabel = label;
    _activeAlarmTime = timeHhmm;
    notifyListeners();
    try {
      await _alarmPlayer.setVolume(1.0);
      await _alarmPlayer.setReleaseMode(ReleaseMode.loop);
      await _alarmPlayer.play(BytesSource(SoundEffects.alarmToneWav()));
    } catch (_) {}
  }

  Future<void> dismissAlarm() async {
    _activeAlarmLabel = null;
    _activeAlarmTime = null;
    notifyListeners();
    try {
      await _alarmPlayer.stop();
    } catch (_) {}
  }

  Future<void> _triggerTimerBeep() async {
    _timerBeepActive = true;
    notifyListeners();
    try {
      await _beepPlayer.setAudioContext(
        AudioContext(
          android: AudioContextAndroid(
            isSpeakerphoneOn: true,
            stayAwake: true,
            contentType: AndroidContentType.sonification,
            usageType: AndroidUsageType.alarm,
            audioFocus: AndroidAudioFocus.gainTransientMayDuck,
          ),
        ),
      );
      await _beepPlayer.setVolume(1.0);
      await _beepPlayer.setReleaseMode(ReleaseMode.release);
      await _beepPlayer.play(BytesSource(SoundEffects.timerDoneBeepWav()));
    } catch (_) {}

    _timerAutoReturn?.cancel();
    _timerAutoReturn = Timer(const Duration(milliseconds: 3000), () {
      if (!_disposed && _timerBeepActive) {
        stopTimerBeep();
      }
    });
  }

  Future<void> stopTimerBeep() async {
    _timerAutoReturn?.cancel();
    _timerBeepActive = false;
    notifyListeners();
    try {
      await _beepPlayer.stop();
    } catch (_) {}
    try {
      await api.deskTimerAction('timer/cancel');
    } catch (_) {}
  }

  @override
  void dispose() {
    _disposed = true;
    api.removeListener(_onSnapshotUpdate);
    _checkTimer?.cancel();
    _timerAutoReturn?.cancel();
    _alarmPlayer.dispose();
    _beepPlayer.dispose();
    super.dispose();
  }
}
