import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'package:flutter/foundation.dart';
import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

import '../config/app_config.dart';
import '../models/lumos_models.dart';

class LumosApiService extends ChangeNotifier {
  static const _prefKeyUrl = 'lumos_backend_url';
  static const _prefKeyAnalyticsSummary = 'lumos_cached_analytics_summary';
  static const _prefKeyAnalyticsHistory = 'lumos_cached_analytics_history';
  static const _prefKeyAnalyticsUpdatedAt = 'lumos_cached_analytics_at';
  static const _requestTimeout = Duration(seconds: 6);
  static const _snapshotEventTypes = <String>{
    'state_snapshot',
    'desk_timer_updated',
    'alarms_updated',
    'reminders_updated',
    'tasks_updated',
    'session_started',
    'session_stopped',
    'session_paused',
    'session_resumed',
  };

  String _baseUrl = AppConfig.defaultBackendUrl;
  String get baseUrl => _baseUrl;

  bool _connected = false;
  bool get connected => _connected;

  Map<String, dynamic>? _snapshot;
  Map<String, dynamic>? get snapshot => _snapshot;

  VisionObservation? get vision {
    final raw = _snapshot?['vision'];
    if (raw is Map<String, dynamic>) {
      return VisionObservation.fromJson(raw);
    }
    return null;
  }

  Map<String, dynamic>? _lastGestureFeedback;
  Map<String, dynamic>? get lastGestureFeedback => _lastGestureFeedback;

  String _localTheme = 'pastel';
  String get uiTheme => (_snapshot?['ui_theme'] as String?) ?? _localTheme;

  WebSocketChannel? _channel;
  StreamSubscription? _wsSub;
  Timer? _reconnectTimer;
  Timer? _weatherTimer;
  bool _disposed = false;

  Future<void> init() async {
    final prefs = await SharedPreferences.getInstance();
    final saved = prefs.getString(_prefKeyUrl);
    if (saved != null && saved.isNotEmpty) {
      _baseUrl = _normalizeUrl(saved);
    } else {
      _baseUrl = await AppConfig.detectDeviceWifiBackendUrl();
    }
    var ok = await fetchSnapshot();
    if (!ok && _baseUrl.startsWith('https://')) {
      _baseUrl = _baseUrl.replaceFirst('https://', 'http://');
      ok = await fetchSnapshot();
      if (ok) {
        await prefs.setString(_prefKeyUrl, _baseUrl);
      }
    }
    if (!ok) {
      final wifiUrl = await AppConfig.detectDeviceWifiBackendUrl();
      if (wifiUrl != _baseUrl) {
        _baseUrl = wifiUrl;
        ok = await fetchSnapshot();
      }
      if (!ok && !kIsWeb) {
        final discovered = await _discoverBackendOnWifiSubnet();
        if (discovered != null) {
          _baseUrl = discovered;
          ok = await fetchSnapshot();
          if (ok) {
            await prefs.setString(_prefKeyUrl, _baseUrl);
          }
        }
      }
      if (!ok && _baseUrl != AppConfig.defaultBackendUrl) {
        _baseUrl = AppConfig.defaultBackendUrl;
        ok = await fetchSnapshot();
      }
    }
    await _connectWebSocket();
    syncWeatherFromPhone();
    _scheduleNextWeatherSync();
  }

  Future<String?> _discoverBackendOnWifiSubnet() async {
    final wifiIp = await AppConfig.detectDeviceWifiIp();
    if (wifiIp == null) return null;
    final parts = wifiIp.split('.');
    if (parts.length != 4) return null;
    final prefix = '${parts[0]}.${parts[1]}.${parts[2]}';
    const port = AppConfig.defaultBackendPort;

    // Probe backend port across the Wi-Fi /24 subnet in fast batches and verify /api/health
    for (var start = 1; start <= 254; start += 32) {
      final end = (start + 31).clamp(1, 254);
      final futures = <Future<String?>>[];
      for (var host = start; host <= end; host++) {
        final candidate = '$prefix.$host';
        futures.add(() async {
          try {
            final sock = await Socket.connect(
              candidate,
              port,
              timeout: const Duration(milliseconds: 280),
            );
            sock.destroy();
            final candidateUrl = 'http://$candidate:$port';
            final healthResp = await http
                .get(Uri.parse('$candidateUrl/api/health'))
                .timeout(const Duration(milliseconds: 600));
            if (healthResp.statusCode == 200) {
              final decoded = jsonDecode(healthResp.body);
              if (decoded is Map<String, dynamic> &&
                  decoded.containsKey('camera_connected')) {
                return candidateUrl;
              }
            }
            return null;
          } catch (_) {
            return null;
          }
        }());
      }
      final results = await Future.wait(futures);
      for (final hit in results) {
        if (hit != null) return hit;
      }
    }
    return null;
  }

  void _scheduleNextWeatherSync() {
    _weatherTimer?.cancel();
    if (_disposed) return;
    final now = DateTime.now();
    final nextSlotMin = ((now.minute ~/ 5) + 1) * 5;
    final target = DateTime(now.year, now.month, now.day, now.hour)
        .add(Duration(minutes: nextSlotMin));
    final delay = target.difference(now);
    _weatherTimer = Timer(delay, () async {
      await syncWeatherFromPhone();
      _scheduleNextWeatherSync();
    });
  }

  Future<void> syncWeatherFromPhone() async {
    if (_disposed) return;
    try {
      final resp = await http
          .get(
            Uri.parse(
              'https://api.open-meteo.com/v1/forecast?latitude=18.52&longitude=73.85&current=temperature_2m,weather_code',
            ),
          )
          .timeout(const Duration(seconds: 5));
      double temp = 24.0;
      String cond = 'Clear';
      if (resp.statusCode == 200) {
        final data = jsonDecode(resp.body) as Map<String, dynamic>;
        final cur = data['current'] as Map<String, dynamic>?;
        if (cur != null) {
          temp = (cur['temperature_2m'] as num?)?.toDouble() ?? 24.0;
          final code = cur['weather_code'] as int? ?? 0;
          cond = code == 0 ? 'Clear' : (code < 4 ? 'Partly Cloudy' : 'Cloudy');
        }
      }
      await uploadWeather(
        locationName: 'Desk Location',
        temperatureC: temp,
        condition: cond,
      );
    } catch (_) {
      // Silently ignore when offline; next 5-min boundary will retry
    }
  }

  String _normalizeUrl(String url) {
    var clean = url.trim().replaceAll(RegExp(r'/+$'), '');
    if (clean.isEmpty) return AppConfig.defaultBackendUrl;
    if (!clean.startsWith('http://') && !clean.startsWith('https://')) {
      clean = 'http://$clean';
    }
    return clean;
  }

  Future<bool> setBackendUrl(String url) async {
    _baseUrl = _normalizeUrl(url);
    var ok = await fetchSnapshot();
    // If user typed https:// against plain-HTTP LAN uvicorn, fall back to http://
    if (!ok && _baseUrl.startsWith('https://')) {
      _baseUrl = _baseUrl.replaceFirst('https://', 'http://');
      ok = await fetchSnapshot();
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString(_prefKeyUrl, _baseUrl);
    _disconnectWs();
    await _connectWebSocket();
    notifyListeners();
    return ok;
  }

  Uri _uri(String path) => Uri.parse('$_baseUrl$path');

  String get _wsUrl {
    if (_baseUrl.startsWith('https://')) {
      return '${_baseUrl.replaceFirst('https://', 'wss://')}/ws/app';
    }
    return '${_baseUrl.replaceFirst('http://', 'ws://')}/ws/app';
  }

  Future<void> _connectWebSocket() async {
    if (_disposed) return;
    _disconnectWs();
    try {
      final ch = WebSocketChannel.connect(Uri.parse(_wsUrl));
      await ch.ready;
      if (_disposed) {
        await ch.sink.close();
        return;
      }
      _channel = ch;
      _wsSub = ch.stream.listen(
        (raw) {
          _connected = true;
          if (raw is! String) return;
          Map<String, dynamic> msg;
          try {
            final decoded = jsonDecode(raw);
            if (decoded is! Map<String, dynamic>) return;
            msg = decoded;
          } catch (_) {
            return;
          }
          final eventType = msg['event_type'] as String?;
          final payload = msg['payload'];
          if (eventType != null &&
              _snapshotEventTypes.contains(eventType) &&
              payload is Map<String, dynamic>) {
            _snapshot = payload;
            if (_snapshot?['ui_theme'] is String) {
              _localTheme = _snapshot!['ui_theme'] as String;
            }
            notifyListeners();
          } else if (eventType == 'theme_updated' &&
              payload is Map<String, dynamic>) {
            final t = payload['ui_theme'] as String?;
            if (t != null) {
              _localTheme = t;
              notifyListeners();
            }
          } else if (eventType == 'gesture_feedback' &&
              payload is Map<String, dynamic>) {
            _lastGestureFeedback = payload;
            notifyListeners();
          } else if (eventType == 'pairing_completed' ||
              eventType == 'pairing_reset') {
            fetchSnapshot();
          }
        },
        onError: (_) => _scheduleReconnect(),
        onDone: () => _scheduleReconnect(),
        cancelOnError: true,
      );
      ch.sink.add(jsonEncode({'action': 'request_snapshot'}));
      _connected = true;
      notifyListeners();
    } catch (_) {
      if (_baseUrl.startsWith('https://')) {
        _baseUrl = _baseUrl.replaceFirst('https://', 'http://');
      }
      _scheduleReconnect();
    }
  }

  void _scheduleReconnect() {
    _connected = false;
    notifyListeners();
    _reconnectTimer?.cancel();
    if (!_disposed) {
      _reconnectTimer = Timer(const Duration(seconds: 3), _connectWebSocket);
    }
  }

  void _disconnectWs() {
    _reconnectTimer?.cancel();
    _reconnectTimer = null;
    _wsSub?.cancel();
    _wsSub = null;
    _channel?.sink.close();
    _channel = null;
  }

  @override
  void dispose() {
    _disposed = true;
    _reconnectTimer?.cancel();
    _weatherTimer?.cancel();
    _disconnectWs();
    super.dispose();
  }

  Future<bool> fetchSnapshot() async {
    try {
      final resp = await http
          .get(_uri('/api/display/state'))
          .timeout(const Duration(seconds: 4));
      if (resp.statusCode == 200) {
        _snapshot = jsonDecode(resp.body) as Map<String, dynamic>;
        if (_snapshot?['ui_theme'] is String) {
          _localTheme = _snapshot!['ui_theme'] as String;
        }
        _connected = true;
        notifyListeners();
        return true;
      }
    } catch (_) {
      _connected = false;
      notifyListeners();
    }
    return false;
  }

  Future<Map<String, dynamic>> fetchPairingQr() async {
    final resp = await http.get(_uri('/api/device/pairing/qr')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to fetch pairing QR (${resp.statusCode})');
    }
    return jsonDecode(resp.body) as Map<String, dynamic>;
  }

  Future<void> submitPairing({
    required String deviceId,
    required String pairingToken,
    required String userName,
  }) async {
    final resp = await http
        .post(
          _uri('/api/device/pair'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'device_id': deviceId,
            'pairing_token': pairingToken,
            'user_name': userName,
          }),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Pairing failed: ${resp.body}');
    }
    await fetchSnapshot();
  }

  Future<UserProfile> getProfile() async {
    final resp = await http.get(_uri('/api/profile')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to load profile (${resp.statusCode})');
    }
    return UserProfile.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
  }

  Future<UserProfile> updateProfile({
    String? name,
    bool? normalPostureEnabled,
    String? uiTheme,
  }) async {
    final body = <String, dynamic>{};
    if (name != null) body['name'] = name;
    if (normalPostureEnabled != null) {
      body['normal_posture_enabled'] = normalPostureEnabled;
    }
    if (uiTheme != null) {
      body['ui_theme'] = uiTheme;
      _localTheme = uiTheme;
      notifyListeners();
    }
    final resp = await http
        .put(
          _uri('/api/profile'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update profile (${resp.statusCode})');
    }
    await fetchSnapshot();
    return UserProfile.fromJson(jsonDecode(resp.body) as Map<String, dynamic>);
  }

  Future<void> startSession({
    required String sessionType,
    int? studyMinutes,
    int? shortBreakMinutes,
    int? longBreakMinutes,
    int? cyclesBeforeLongBreak,
  }) async {
    final resp = await http
        .post(
          _uri('/api/sessions/start'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'session_type': sessionType,
            if (studyMinutes != null) 'pomodoro_study_minutes': studyMinutes,
            if (shortBreakMinutes != null)
              'pomodoro_short_break_minutes': shortBreakMinutes,
            if (longBreakMinutes != null)
              'pomodoro_long_break_minutes': longBreakMinutes,
            if (cyclesBeforeLongBreak != null)
              'pomodoro_cycles_before_long_break': cyclesBeforeLongBreak,
          }),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to start session (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> stopSession() async {
    final resp = await http.post(_uri('/api/sessions/stop')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to stop session (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> deleteSession(int id) async {
    final resp = await http.delete(_uri('/api/sessions/$id')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to delete session (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> clearSessionHistory() async {
    final resp = await http.delete(_uri('/api/sessions')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to clear session history (${resp.statusCode})');
    }
    final prefs = await SharedPreferences.getInstance();
    await prefs.remove(_prefKeyAnalyticsHistory);
    await prefs.remove(_prefKeyAnalyticsSummary);
    await fetchSnapshot();
  }

  Future<({AnalyticsSummary summary, bool fromCache, String? cachedAt})>
      getAnalyticsSummaryWithCache() async {
    final prefs = await SharedPreferences.getInstance();
    try {
      final resp = await http
          .get(_uri('/api/analytics/summary'))
          .timeout(const Duration(seconds: 4));
      if (resp.statusCode == 200) {
        await prefs.setString(_prefKeyAnalyticsSummary, resp.body);
        final nowIso = DateTime.now().toLocal().toString().substring(0, 16);
        await prefs.setString(_prefKeyAnalyticsUpdatedAt, nowIso);
        return (
          summary: AnalyticsSummary.fromJson(
            jsonDecode(resp.body) as Map<String, dynamic>,
          ),
          fromCache: false,
          cachedAt: nowIso,
        );
      }
    } catch (_) {}

    final cached = prefs.getString(_prefKeyAnalyticsSummary);
    if (cached != null) {
      return (
        summary: AnalyticsSummary.fromJson(
          jsonDecode(cached) as Map<String, dynamic>,
        ),
        fromCache: true,
        cachedAt: prefs.getString(_prefKeyAnalyticsUpdatedAt),
      );
    }
    throw Exception('Offline and no cached analytics available');
  }

  Future<List<StudySessionItem>> getSessionHistoryWithCache() async {
    final prefs = await SharedPreferences.getInstance();
    try {
      final resp = await http
          .get(_uri('/api/sessions/history'))
          .timeout(const Duration(seconds: 4));
      if (resp.statusCode == 200) {
        await prefs.setString(_prefKeyAnalyticsHistory, resp.body);
        final list = jsonDecode(resp.body) as List<dynamic>;
        return list
            .map((e) => StudySessionItem.fromJson(e as Map<String, dynamic>))
            .toList();
      }
    } catch (_) {}

    final cached = prefs.getString(_prefKeyAnalyticsHistory);
    if (cached != null) {
      final list = jsonDecode(cached) as List<dynamic>;
      return list
          .map((e) => StudySessionItem.fromJson(e as Map<String, dynamic>))
          .toList();
    }
    return [];
  }

  // Tasks
  Future<void> createTask(
    String title, {
    String priority = 'medium',
    DateTime? dueAt,
  }) async {
    final resp = await http
        .post(
          _uri('/api/tasks'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'title': title,
            'priority': priority,
            if (dueAt != null) 'due_at': dueAt.toUtc().toIso8601String(),
          }),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 201) {
      throw Exception('Failed to create task (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> toggleTask(int id, bool completed) async {
    final resp = await http
        .put(
          _uri('/api/tasks/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'completed': completed}),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update task (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> updateTask(
    int id, {
    String? title,
    String? priority,
    DateTime? dueAt,
    bool clearDueAt = false,
  }) async {
    final body = <String, dynamic>{};
    if (title != null) body['title'] = title;
    if (priority != null) body['priority'] = priority;
    if (clearDueAt) {
      body['due_at'] = null;
    } else if (dueAt != null) {
      body['due_at'] = dueAt.toUtc().toIso8601String();
    }
    final resp = await http
        .put(
          _uri('/api/tasks/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update task (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  // Desk Stopwatch & Timer (Clock tab)
  Future<void> deskTimerAction(String path, {Map<String, dynamic>? body}) async {
    final resp = await http
        .post(
          _uri('/api/v1/desk-timer/$path'),
          headers: {'Content-Type': 'application/json'},
          body: body != null ? jsonEncode(body) : null,
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Desk timer action failed (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> deleteTask(int id) async {
    final resp = await http.delete(_uri('/api/tasks/$id')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to delete task (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  // Alarms
  Future<void> createAlarm(String label, String timeHhmm) async {
    final resp = await http
        .post(
          _uri('/api/alarms'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'label': label, 'time_hhmm': timeHhmm, 'enabled': true}),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 201) {
      throw Exception('Failed to create alarm (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> toggleAlarm(int id, bool enabled) async {
    final resp = await http
        .put(
          _uri('/api/alarms/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'enabled': enabled}),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update alarm (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> updateAlarm(int id, {String? label, String? timeHhmm}) async {
    final body = <String, dynamic>{};
    if (label != null) body['label'] = label;
    if (timeHhmm != null) body['time_hhmm'] = timeHhmm;
    final resp = await http
        .put(
          _uri('/api/alarms/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update alarm (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> deleteAlarm(int id) async {
    final resp = await http.delete(_uri('/api/alarms/$id')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to delete alarm (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  // Reminders
  Future<void> createReminder(String title, DateTime remindAtLocal) async {
    final resp = await http
        .post(
          _uri('/api/reminders'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'title': title,
            'remind_at': remindAtLocal.toUtc().toIso8601String(),
          }),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 201) {
      throw Exception('Failed to create reminder (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> toggleReminder(int id, bool completed) async {
    final resp = await http
        .put(
          _uri('/api/reminders/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({'completed': completed}),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update reminder (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> updateReminder(int id, {String? title, DateTime? remindAtLocal}) async {
    final body = <String, dynamic>{};
    if (title != null) body['title'] = title;
    if (remindAtLocal != null) {
      body['remind_at'] = remindAtLocal.toUtc().toIso8601String();
    }
    final resp = await http
        .put(
          _uri('/api/reminders/$id'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode(body),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to update reminder (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  Future<void> deleteReminder(int id) async {
    final resp = await http.delete(_uri('/api/reminders/$id')).timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to delete reminder (${resp.statusCode})');
    }
    await fetchSnapshot();
  }

  // Weather upload (phone fetches weather and uploads to backend)
  Future<void> uploadWeather({
    required String locationName,
    required double temperatureC,
    required String condition,
  }) async {
    final resp = await http
        .put(
          _uri('/api/weather'),
          headers: {'Content-Type': 'application/json'},
          body: jsonEncode({
            'location_name': locationName,
            'temperature_c': temperatureC,
            'condition': condition,
          }),
        )
        .timeout(_requestTimeout);
    if (resp.statusCode != 200) {
      throw Exception('Failed to upload weather (${resp.statusCode})');
    }
    await fetchSnapshot();
  }
}
