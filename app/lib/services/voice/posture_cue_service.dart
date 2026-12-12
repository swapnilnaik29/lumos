import 'dart:async';
import 'dart:collection';
import 'dart:convert';
import 'dart:io';

import 'package:audioplayers/audioplayers.dart';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:path_provider/path_provider.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../lumos_api_service.dart';

/// Caches Bumblebee posture & attention coaching WAV files locally on the phone
/// and plays them sequentially:
/// - Speaks each distinct error once per bad-posture/inattention episode.
/// - Queues a second distinct error and plays it after the first finishes.
/// - Always finishes the full spoken warning even if posture is corrected mid-speech.
/// - Can be muted/unmuted from the app bar.
class PostureCueService extends ChangeNotifier {
  static const _prefMetaKey = 'bumblebee_cues_meta_v1';
  static const _prefMutedKey = 'bumblebee_cues_muted_v1';
  static const _cueKeys = [
    'attention_lost',
    'person_absent',
    'posture_slouch',
    'posture_head_tilt',
    'posture_shoulder_tilt',
    'posture_generic',
  ];

  final LumosApiService api;
  final bool Function() isBusy;
  final AudioPlayer _player = AudioPlayer();

  final Map<String, String> _localFiles = {};
  final Queue<String> _cueQueue = Queue<String>();
  final Set<String> _spokenInEpisode = <String>{};

  String? _cachedMeta;
  bool _fetching = false;
  bool _disposed = false;
  bool _isPlaying = false;
  bool _muted = false;
  bool get muted => _muted;

  Timer? _debounceTimer;
  Timer? _clearEpisodeTimer;
  Timer? _playbackWatchdog;
  String? _pendingCueKey;
  StreamSubscription? _playerCompleteSub;
  StreamSubscription? _playerStateSub;

  static const Duration _debounceDelay = Duration(milliseconds: 500);
  static const Duration _episodeResetDelay = Duration(milliseconds: 1500);

  PostureCueService({required this.api, required this.isBusy}) {
    _configureAudioContext();
    _playerCompleteSub = _player.onPlayerComplete.listen((_) {
      _onTrackFinished();
    });
    _playerStateSub = _player.onPlayerStateChanged.listen((state) {
      if (_isPlaying && (state == PlayerState.completed || state == PlayerState.stopped)) {
        _onTrackFinished();
      }
    });
    api.addListener(_onSnapshotUpdate);
    _initFromDisk();
  }

  Future<void> _configureAudioContext() async {
    try {
      await _player.setAudioContext(
        AudioContext(
          android: AudioContextAndroid(
            isSpeakerphoneOn: true,
            stayAwake: false,
            contentType: AndroidContentType.speech,
            usageType: AndroidUsageType.assistant,
            audioFocus: AndroidAudioFocus.gainTransientMayDuck,
          ),
        ),
      );
    } catch (_) {}
  }

  void _onTrackFinished() {
    if (!_isPlaying) return;
    _playbackWatchdog?.cancel();
    _isPlaying = false;
    _playNextInQueue();
  }

  Future<Directory> _cueDir() async {
    final docs = await getApplicationDocumentsDirectory();
    final dir = Directory('${docs.path}/bumblebee_cues');
    if (!await dir.exists()) {
      await dir.create(recursive: true);
    }
    return dir;
  }

  Future<void> _initFromDisk() async {
    if (kIsWeb || _disposed) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      _muted = prefs.getBool(_prefMutedKey) ?? false;
      notifyListeners();

      final meta = prefs.getString(_prefMetaKey);
      if (meta == null) return;
      final dir = await _cueDir();
      final loaded = <String, String>{};
      for (final key in _cueKeys) {
        final f = File('${dir.path}/$key.wav');
        if (await f.exists() && await f.length() > 44) {
          loaded[key] = f.path;
        }
      }
      if (loaded.length == _cueKeys.length) {
        _localFiles
          ..clear()
          ..addAll(loaded);
        _cachedMeta = meta;
      }
    } catch (_) {}
  }

  Future<void> setMuted(bool value) async {
    _muted = value;
    if (_muted) {
      _cueQueue.clear();
      _debounceTimer?.cancel();
      _pendingCueKey = null;
      try {
        await _player.stop();
      } catch (_) {}
      _isPlaying = false;
    }
    notifyListeners();
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_prefMutedKey, _muted);
    } catch (_) {}
  }

  Future<void> _ensureCuesForUser(String userName) async {
    if (kIsWeb || _fetching || _disposed) return;
    final cleanName = userName.trim().isEmpty ? 'Friend' : userName.trim();
    if (_cachedMeta != null &&
        _cachedMeta!.startsWith('$cleanName|') &&
        _localFiles.length == _cueKeys.length) {
      return;
    }

    _fetching = true;
    try {
      final resp = await http
          .get(
            Uri.parse(
              '${api.baseUrl}/api/v1/voice/cues?name=${Uri.encodeQueryComponent(cleanName)}',
            ),
          )
          .timeout(const Duration(seconds: 20));
      if (resp.statusCode != 200) return;

      final body = jsonDecode(resp.body) as Map<String, dynamic>;
      final speaker = (body['speaker'] as String?) ?? 'default';
      final cues = body['cues'] as Map<String, dynamic>?;
      if (cues == null || cues.isEmpty) return;

      final meta = '$cleanName|$speaker';
      final dir = await _cueDir();
      final nextFiles = <String, String>{};

      for (final entry in cues.entries) {
        final b64 = entry.value as String?;
        if (b64 == null || b64.isEmpty) continue;
        final file = File('${dir.path}/${entry.key}.wav');
        await file.writeAsBytes(base64Decode(b64), flush: true);
        nextFiles[entry.key] = file.path;
      }

      if (nextFiles.isNotEmpty) {
        _localFiles
          ..clear()
          ..addAll(nextFiles);
        _cachedMeta = meta;
        final prefs = await SharedPreferences.getInstance();
        await prefs.setString(_prefMetaKey, meta);
      }
    } catch (_) {
    } finally {
      _fetching = false;
    }
  }

  void _onSnapshotUpdate() {
    if (_disposed) return;
    final snap = api.snapshot;
    if (snap == null) return;

    final userName = (snap['user_name'] as String?) ?? 'Friend';
    _ensureCuesForUser(userName);

    if (_muted) return;

    final cueKey = _determineCueKey(snap);
    if (cueKey == null) {
      _pendingCueKey = null;
      _debounceTimer?.cancel();
      // Warning is gone: remove any unplayed warnings from queue,
      // while letting any currently playing sentence finish completely.
      _cueQueue.clear();
      if (_spokenInEpisode.isNotEmpty && !(_clearEpisodeTimer?.isActive ?? false)) {
        _clearEpisodeTimer = Timer(_episodeResetDelay, () {
          _spokenInEpisode.clear();
        });
      }
      return;
    }

    // If an older unplayed warning in the queue is no longer active, remove it
    _cueQueue.removeWhere((queuedKey) => queuedKey != cueKey);
    _clearEpisodeTimer?.cancel();

    // Speak each error only once per episode
    if (_spokenInEpisode.contains(cueKey)) {
      return;
    }

    if (_pendingCueKey == cueKey && (_debounceTimer?.isActive ?? false)) {
      return;
    }

    _pendingCueKey = cueKey;
    _debounceTimer?.cancel();
    _debounceTimer = Timer(_debounceDelay, () {
      _enqueueAndPlay(cueKey);
    });
  }

  String? _determineCueKey(Map<String, dynamic> snap) {
    final cameraConnected = snap['camera_connected'] as bool? ?? false;
    if (!cameraConnected) return null;

    final mode = (snap['mode'] as String?) ?? 'normal';
    final vision = snap['vision'] as Map<String, dynamic>? ?? {};
    final session = snap['session'] as Map<String, dynamic>? ?? {};

    final postureWarning = snap['posture_warning_active'] as bool? ?? false;
    final postureState = ((vision['posture_state'] as String?) ?? 'unknown').toLowerCase();
    final postureReason = ((vision['posture_reason'] as String?) ?? '').toLowerCase();
    final attentionState = ((vision['attention_state'] as String?) ?? 'unknown').toLowerCase();

    if (mode == 'study') {
      final focusActive = session['focus_active'] as bool? ?? false;
      if (!focusActive) {
        final pauseReason = ((session['pause_reason'] as String?) ?? '').toLowerCase();
        if (pauseReason == 'user_paused' || pauseReason == 'awaiting_focus_conditions') {
          return null;
        }
        if (pauseReason.contains('person_absent')) {
          return 'person_absent';
        }
        if (attentionState == 'inattentive' || pauseReason.startsWith('inattentive')) {
          return 'attention_lost';
        }
        if (postureWarning || postureState == 'incorrect' || pauseReason.startsWith('posture_incorrect')) {
          return _mapPostureReason(postureReason);
        }
      }
    }

    if (postureWarning || (postureState == 'incorrect' && (snap['effective_posture_enabled'] as bool? ?? false))) {
      return _mapPostureReason(postureReason);
    }
    return null;
  }

  String _mapPostureReason(String reason) {
    if (reason.contains('slouch') || reason.contains('torso') || reason.contains('lean')) {
      return 'posture_slouch';
    }
    if (reason.contains('head') || reason.contains('neck') || reason.contains('forward')) {
      return 'posture_head_tilt';
    }
    if (reason.contains('shoulder')) {
      return 'posture_shoulder_tilt';
    }
    return 'posture_generic';
  }

  void _enqueueAndPlay(String cueKey) {
    if (_disposed || _muted) return;
    if (_spokenInEpisode.contains(cueKey)) return;
    _spokenInEpisode.add(cueKey);
    if (!_cueQueue.contains(cueKey)) {
      _cueQueue.add(cueKey);
    }
    if (!_isPlaying) {
      _playNextInQueue();
    }
  }

  Future<void> _playNextInQueue() async {
    if (_disposed || _muted || _isPlaying || _cueQueue.isEmpty) return;
    if (isBusy()) {
      // Retry shortly after active voice chat / alarm ends
      Timer(const Duration(seconds: 2), _playNextInQueue);
      return;
    }

    final cueKey = _cueQueue.removeFirst();
    final filePath = _localFiles[cueKey] ?? _localFiles['posture_generic'];
    if (filePath == null || !File(filePath).existsSync()) {
      _playNextInQueue();
      return;
    }

    _isPlaying = true;
    _playbackWatchdog?.cancel();
    _playbackWatchdog = Timer(const Duration(seconds: 7), () {
      // Safety fallback if Android audio callback is ever dropped
      _onTrackFinished();
    });
    try {
      await _player.setVolume(1.0);
      await _player.setReleaseMode(ReleaseMode.release);
      await _player.play(DeviceFileSource(filePath));
    } catch (_) {
      _onTrackFinished();
    }
  }

  @override
  void dispose() {
    _disposed = true;
    api.removeListener(_onSnapshotUpdate);
    _debounceTimer?.cancel();
    _clearEpisodeTimer?.cancel();
    _playbackWatchdog?.cancel();
    _playerCompleteSub?.cancel();
    _playerStateSub?.cancel();
    _player.dispose();
    super.dispose();
  }
}
