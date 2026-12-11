import 'dart:async';
import 'dart:convert';
import 'package:flutter/material.dart';
import 'package:http/http.dart' as http;

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class DashboardScreen extends StatefulWidget {
  final LumosApiService api;

  const DashboardScreen({super.key, required this.api});

  @override
  State<DashboardScreen> createState() => _DashboardScreenState();
}

class _DashboardScreenState extends State<DashboardScreen> {
  final _studyMinCtrl = TextEditingController(text: '25');
  final _shortBreakCtrl = TextEditingController(text: '5');
  final _longBreakCtrl = TextEditingController(text: '15');
  final _cyclesCtrl = TextEditingController(text: '4');
  bool _busy = false;
  late Timer _clockTimer;
  DateTime _now = DateTime.now();
  int _localTimerTickOffset = 0;
  int _localSwTickOffset = 0;

  @override
  void initState() {
    super.initState();
    _clockTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      final dt = widget.api.snapshot?['desk_timer'] as Map<String, dynamic>?;
      final sw = dt?['stopwatch'] as Map<String, dynamic>?;
      final tm = dt?['timer'] as Map<String, dynamic>?;
      final swRunning = sw?['state'] == 'running';
      final tmRunning = tm?['state'] == 'running';
      if (tmRunning) {
        final baseRem = ((tm?['remaining_seconds'] as num?) ?? 0).toInt();
        if (baseRem - _localTimerTickOffset <= 1) {
          widget.api.fetchSnapshot();
        }
      }
      setState(() {
        _now = DateTime.now();
        _localSwTickOffset = swRunning ? _localSwTickOffset + 1 : 0;
        _localTimerTickOffset = tmRunning ? _localTimerTickOffset + 1 : 0;
      });
    });
  }

  Future<void> _openTimerDialog() async {
    final minCtrl = TextEditingController(text: '5');
    final mins = await showDialog<int>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: const Text('Start Timer'),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Wrap(
              spacing: 8,
              children: [1, 5, 10, 15, 25].map((m) {
                return ActionChip(
                  label: Text('${m}m'),
                  onPressed: () => Navigator.pop(ctx, m),
                );
              }).toList(),
            ),
            const SizedBox(height: 12),
            TextField(
              controller: minCtrl,
              keyboardType: TextInputType.number,
              decoration: const InputDecoration(labelText: 'Custom minutes'),
            ),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(ctx), child: const Text('Cancel')),
          FilledButton(
            onPressed: () => Navigator.pop(ctx, int.tryParse(minCtrl.text.trim()) ?? 5),
            child: const Text('Start'),
          ),
        ],
      ),
    );
    if (mins != null && mins > 0) {
      await widget.api.deskTimerAction('timer/start', body: {'duration_seconds': mins * 60, 'label': '${mins}m Timer'});
    }
  }

  @override
  void dispose() {
    _clockTimer.cancel();
    _studyMinCtrl.dispose();
    _shortBreakCtrl.dispose();
    _longBreakCtrl.dispose();
    _cyclesCtrl.dispose();
    super.dispose();
  }

  String _greeting() {
    if (_now.hour < 12) return 'Good morning';
    if (_now.hour < 17) return 'Good afternoon';
    return 'Good evening';
  }

  String _dateLabel() {
    const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
    const months = [
      'Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun',
      'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec',
    ];
    return '${days[_now.weekday - 1]}, ${_now.day} ${months[_now.month - 1]}';
  }

  String _fmtSec(num? sec) {
    if (sec == null) return '--:--';
    final total = sec.toInt().clamp(0, 999999);
    final h = total ~/ 3600;
    final m = (total % 3600) ~/ 60;
    final s = total % 60;
    if (h > 0) {
      return '${h.toString().padLeft(2, '0')}:${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
    }
    return '${m.toString().padLeft(2, '0')}:${s.toString().padLeft(2, '0')}';
  }

  Future<void> _syncWeatherFromPhone() async {
    setState(() => _busy = true);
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
      await widget.api.uploadWeather(
        locationName: 'Desk Location',
        temperatureC: temp,
        condition: cond,
      );
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Weather updated: ${temp.toStringAsFixed(0)}°C $cond')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not sync weather: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.api,
      builder: (context, _) {
        final snap = widget.api.snapshot;
        final userName = snap?['user_name'] as String? ?? 'Friend';
        final mode = snap?['mode'] as String? ?? 'normal';
        final weather = snap?['weather'] as Map<String, dynamic>?;
        final tasks = ((snap?['tasks'] as List<dynamic>?) ?? [])
            .map((e) => TaskItem.fromJson(e as Map<String, dynamic>))
            .toList();
        final doneTasks = tasks.where((t) => t.completed).length;

        final reminders = ((snap?['reminders'] as List<dynamic>?) ?? [])
            .map((e) => ReminderItem.fromJson(e as Map<String, dynamic>))
            .where((r) => !r.completed)
            .toList();

        final sessionInfo = snap?['session'] as Map<String, dynamic>? ?? {};
        final activeSession = sessionInfo['active_session'] as Map<String, dynamic>?;

        final hh = _now.hour.toString().padLeft(2, '0');
        final mm = _now.minute.toString().padLeft(2, '0');

        return RefreshIndicator(
          onRefresh: widget.api.fetchSnapshot,
          child: ListView(
            padding: const EdgeInsets.fromLTRB(18, 8, 18, 28),
            children: [
              // Greeting + Date
              Text(
                '${_greeting()}, $userName',
                style: TextStyle(
                  fontSize: 22,
                  fontWeight: FontWeight.w800,
                  color: LumosTheme.navy,
                ),
              ),
              const SizedBox(height: 2),
              Text(
                _dateLabel(),
                style: TextStyle(fontSize: 14, color: LumosTheme.muted),
              ),
              const SizedBox(height: 16),

              // Hero Clock & Weather Row
              Row(
                children: [
                  Expanded(
                    flex: 6,
                    child: Container(
                      padding: const EdgeInsets.all(20),
                      decoration: LumosTheme.softCard(color: LumosTheme.white),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            '$hh:$mm',
                            style: TextStyle(
                              fontSize: 44,
                              fontWeight: FontWeight.w800,
                              color: LumosTheme.navy,
                              height: 1.05,
                            ),
                          ),
                          const SizedBox(height: 8),
                          Container(
                            padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                            decoration: BoxDecoration(
                              color: mode == 'study'
                                  ? LumosTheme.skySoft
                                  : (mode == 'break' ? LumosTheme.lavenderSoft : LumosTheme.mintSoft),
                              borderRadius: BorderRadius.circular(12),
                            ),
                            child: Text(
                              '${mode[0].toUpperCase()}${mode.substring(1)} Mode',
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: LumosTheme.navy,
                              ),
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    flex: 5,
                    child: InkWell(
                      borderRadius: BorderRadius.circular(20),
                      onTap: _busy ? null : _syncWeatherFromPhone,
                      child: Container(
                        padding: const EdgeInsets.all(18),
                        decoration: LumosTheme.softCard(color: LumosTheme.skySoft),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Icon(Icons.wb_sunny_outlined, color: LumosTheme.navy, size: 22),
                            const SizedBox(height: 8),
                            Text(
                              weather != null
                                  ? '${(weather['temperature_c'] as num).toStringAsFixed(0)}°C'
                                  : '--°',
                              style: TextStyle(
                                fontSize: 24,
                                fontWeight: FontWeight.w800,
                                color: LumosTheme.navy,
                              ),
                            ),
                            Text(
                              weather?['condition'] as String? ?? 'Tap to sync',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(
                                fontSize: 12,
                                fontWeight: FontWeight.w600,
                                color: LumosTheme.navy,
                              ),
                            ),
                            Text(
                              weather?['location_name'] as String? ?? 'Local',
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 11, color: LumosTheme.muted),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 14),

              // Stopwatch & Timer UI inside Clock Tab (no separate tab)
              Builder(
                builder: (context) {
                  final dt = snap?['desk_timer'] as Map<String, dynamic>? ?? {};
                  final sw = dt['stopwatch'] as Map<String, dynamic>? ?? {};
                  final tm = dt['timer'] as Map<String, dynamic>? ?? {};
                  final swState = sw['state'] as String? ?? 'idle';
                  final tmState = tm['state'] as String? ?? 'idle';
                  final swSec = ((sw['elapsed_seconds'] as num?)?.toInt() ?? 0) +
                      (swState == 'running' ? _localSwTickOffset : 0);
                  final tmDur = ((tm['duration_seconds'] as num?)?.toDouble() ?? 1.0).clamp(1.0, 999999.0);
                  final tmBaseRem = (tm['remaining_seconds'] as num?)?.toInt() ?? 0;
                  final tmSec = tmState == 'running'
                      ? (tmBaseRem - _localTimerTickOffset).clamp(0, 999999)
                      : tmBaseRem;

                  return Container(
                    padding: const EdgeInsets.all(14),
                    decoration: LumosTheme.softCard(color: LumosTheme.white),
                    child: Column(
                      children: [
                        Row(
                          children: [
                            Expanded(
                              child: Container(
                                padding: const EdgeInsets.all(10),
                                decoration: BoxDecoration(
                                  color: LumosTheme.skySoft.withValues(alpha: 0.45),
                                  borderRadius: BorderRadius.circular(14),
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Icon(Icons.timer_outlined, size: 16, color: LumosTheme.navy),
                                        const SizedBox(width: 4),
                                        Text('STOPWATCH', style: TextStyle(fontSize: 10, fontWeight: FontWeight.w800, color: LumosTheme.muted)),
                                      ],
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      swState == 'idle' ? '00:00' : _fmtSec(swSec),
                                      style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: LumosTheme.navy),
                                    ),
                                    const SizedBox(height: 4),
                                    Row(
                                      children: [
                                        if (swState == 'idle')
                                          FilledButton.tonal(
                                            onPressed: () {
                                              _localSwTickOffset = 0;
                                              widget.api.deskTimerAction('stopwatch/start');
                                            },
                                            child: const Text('Start'),
                                          )
                                        else ...[
                                          IconButton.filledTonal(
                                            visualDensity: VisualDensity.compact,
                                            icon: Icon(swState == 'running' ? Icons.pause_rounded : Icons.play_arrow_rounded, size: 18),
                                            onPressed: () {
                                              _localSwTickOffset = 0;
                                              widget.api.deskTimerAction(
                                                swState == 'running' ? 'stopwatch/pause' : 'stopwatch/resume',
                                              );
                                            },
                                          ),
                                          const SizedBox(width: 6),
                                          IconButton.outlined(
                                            visualDensity: VisualDensity.compact,
                                            icon: const Icon(Icons.refresh_rounded, size: 18),
                                            onPressed: () {
                                              _localSwTickOffset = 0;
                                              widget.api.deskTimerAction('stopwatch/reset');
                                            },
                                          ),
                                        ],
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                            ),
                            const SizedBox(width: 10),
                            Expanded(
                              child: Container(
                                padding: const EdgeInsets.all(10),
                                decoration: BoxDecoration(
                                  color: (tmState == 'finished' ? LumosTheme.coralSoft : LumosTheme.yellowSoft)
                                      .withValues(alpha: 0.55),
                                  borderRadius: BorderRadius.circular(14),
                                ),
                                child: Column(
                                  crossAxisAlignment: CrossAxisAlignment.start,
                                  children: [
                                    Row(
                                      children: [
                                        Icon(Icons.hourglass_bottom_rounded, size: 16, color: LumosTheme.navy),
                                        const SizedBox(width: 4),
                                        Text(
                                          tmState == 'finished' ? "TIME'S UP!" : 'TIMER',
                                          style: TextStyle(fontSize: 10, fontWeight: FontWeight.w800, color: LumosTheme.muted),
                                        ),
                                      ],
                                    ),
                                    const SizedBox(height: 6),
                                    Text(
                                      tmState == 'idle'
                                          ? '00:00'
                                          : (tmState == 'finished' ? '00:00' : _fmtSec(tmSec)),
                                      style: TextStyle(fontSize: 22, fontWeight: FontWeight.w800, color: LumosTheme.navy),
                                    ),
                                    const SizedBox(height: 4),
                                    Row(
                                      children: [
                                        if (tmState == 'idle' || tmState == 'finished')
                                          FilledButton.tonal(
                                            onPressed: () {
                                              _localTimerTickOffset = 0;
                                              _openTimerDialog();
                                            },
                                            child: const Text('Set Timer'),
                                          )
                                        else ...[
                                          IconButton.filledTonal(
                                            visualDensity: VisualDensity.compact,
                                            icon: Icon(tmState == 'running' ? Icons.pause_rounded : Icons.play_arrow_rounded, size: 18),
                                            onPressed: () {
                                              _localTimerTickOffset = 0;
                                              widget.api.deskTimerAction(
                                                tmState == 'running' ? 'timer/pause' : 'timer/resume',
                                              );
                                            },
                                          ),
                                          const SizedBox(width: 6),
                                          IconButton.outlined(
                                            visualDensity: VisualDensity.compact,
                                            icon: const Icon(Icons.close_rounded, size: 18),
                                            onPressed: () {
                                              _localTimerTickOffset = 0;
                                              widget.api.deskTimerAction('timer/cancel');
                                            },
                                          ),
                                        ],
                                      ],
                                    ),
                                  ],
                                ),
                              ),
                            ),
                          ],
                        ),
                        if (tmState == 'running' || tmState == 'paused') ...[
                          const SizedBox(height: 10),
                          ClipRRect(
                            borderRadius: BorderRadius.circular(6),
                            child: LinearProgressIndicator(
                              value: (tmSec / tmDur).clamp(0.0, 1.0),
                              minHeight: 6,
                              backgroundColor: LumosTheme.bg,
                              valueColor: AlwaysStoppedAnimation<Color>(LumosTheme.navy),
                            ),
                          ),
                        ],
                      ],
                    ),
                  );
                },
              ),
              const SizedBox(height: 14),

              // Task Progress (Circular) + Next Reminder Row
              Row(
                children: [
                  Expanded(
                    child: Container(
                      padding: const EdgeInsets.all(16),
                      decoration: LumosTheme.softCard(color: LumosTheme.mintSoft),
                      child: Row(
                        children: [
                          SizedBox(
                            width: 52,
                            height: 52,
                            child: Stack(
                              alignment: Alignment.center,
                              children: [
                                CircularProgressIndicator(
                                  value: tasks.isEmpty ? 0 : doneTasks / tasks.length,
                                  strokeWidth: 6,
                                  backgroundColor: LumosTheme.white,
                                  valueColor: AlwaysStoppedAnimation<Color>(LumosTheme.navy),
                                ),
                                Text(
                                  '$doneTasks/${tasks.length}',
                                  style: TextStyle(
                                    fontSize: 12,
                                    fontWeight: FontWeight.w800,
                                    color: LumosTheme.navy,
                                  ),
                                ),
                              ],
                            ),
                          ),
                          const SizedBox(width: 12),
                          Expanded(
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'TASKS',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.muted,
                                    letterSpacing: 0.6,
                                  ),
                                ),
                                SizedBox(height: 2),
                                Text(
                                  'Completed',
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.navy,
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                  ),
                  const SizedBox(width: 12),
                  Expanded(
                    child: Container(
                      padding: const EdgeInsets.all(16),
                      decoration: LumosTheme.softCard(color: LumosTheme.lavenderSoft),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            mainAxisAlignment: MainAxisAlignment.spaceBetween,
                            children: [
                              Text(
                                'NEXT REMINDER',
                                style: TextStyle(
                                  fontSize: 11,
                                  fontWeight: FontWeight.w700,
                                  color: LumosTheme.muted,
                                  letterSpacing: 0.6,
                                ),
                              ),
                              Icon(Icons.notifications_none_rounded, size: 16, color: LumosTheme.navy),
                            ],
                          ),
                          const SizedBox(height: 6),
                          Text(
                            reminders.isNotEmpty ? reminders.first.title : 'All caught up',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(
                              fontSize: 15,
                              fontWeight: FontWeight.w700,
                              color: LumosTheme.navy,
                            ),
                          ),
                          const SizedBox(height: 4),
                          Text(
                            reminders.isNotEmpty
                                ? _formatLocalIso(reminders.first.remindAt)
                                : 'No upcoming items',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                          ),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
              const SizedBox(height: 16),

              // Study Session Card (preserves Simple Study & Pomodoro controls)
              Container(
                padding: const EdgeInsets.all(18),
                decoration: LumosTheme.softCard(color: LumosTheme.peachSoft),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          'Focus & Study',
                          style: TextStyle(
                            fontSize: 17,
                            fontWeight: FontWeight.w700,
                            color: LumosTheme.navy,
                          ),
                        ),
                        Icon(
                          activeSession != null && mode != 'normal'
                              ? Icons.timer_rounded
                              : Icons.auto_awesome_outlined,
                          color: LumosTheme.navy,
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    if (activeSession != null && mode != 'normal') ...[
                      Text(
                        mode == 'break' && sessionInfo['phase_remaining_seconds'] != null
                            ? _fmtSec(sessionInfo['phase_remaining_seconds'] as num?)
                            : _fmtSec(activeSession['focused_seconds'] as num?),
                        style: TextStyle(
                          fontSize: 34,
                          fontWeight: FontWeight.w800,
                          color: LumosTheme.navy,
                        ),
                      ),
                      Text(
                        mode == 'break'
                            ? 'Break time remaining'
                            : (sessionInfo['focus_active'] == true
                                ? 'Focus active • Good posture'
                                : 'Paused: ${(sessionInfo['pause_reason'] ?? 'waiting').toString().replaceAll('_', ' ')}'),
                        style: TextStyle(fontSize: 13, color: LumosTheme.muted),
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: LumosTheme.navy,
                            foregroundColor: LumosTheme.white,
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                          ),
                          onPressed: _busy ? null : widget.api.stopSession,
                          icon: Icon(Icons.stop_rounded),
                          label: Text('End Session'),
                        ),
                      ),
                    ] else ...[
                      Row(
                        children: [
                          Expanded(
                            child: FilledButton.icon(
                              style: FilledButton.styleFrom(
                                backgroundColor: LumosTheme.navy,
                                foregroundColor: LumosTheme.white,
                                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                              ),
                              onPressed: _busy
                                  ? null
                                  : () => widget.api.startSession(sessionType: 'simple'),
                              icon: Icon(Icons.play_arrow_rounded),
                              label: Text('Quick Study'),
                            ),
                          ),
                          const SizedBox(width: 10),
                          Expanded(
                            child: FilledButton.tonalIcon(
                              style: FilledButton.styleFrom(
                                backgroundColor: LumosTheme.white,
                                foregroundColor: LumosTheme.navy,
                                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                              ),
                              onPressed: _busy ? null : _showPomodoroSheet,
                              icon: Icon(Icons.timer_outlined),
                              label: Text('Pomodoro'),
                            ),
                          ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }

  String _formatLocalIso(String iso) {
    try {
      final dt = DateTime.parse(iso).toLocal();
      final hh = dt.hour.toString().padLeft(2, '0');
      final mm = dt.minute.toString().padLeft(2, '0');
      return '${dt.day}/${dt.month} at $hh:$mm';
    } catch (_) {
      return iso;
    }
  }

  Future<void> _showPomodoroSheet() async {
    await showModalBottomSheet<void>(
      context: context,
      isScrollControlled: true,
      backgroundColor: LumosTheme.bg,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => Padding(
        padding: EdgeInsets.fromLTRB(20, 20, 20, MediaQuery.of(ctx).viewInsets.bottom + 24),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              'Pomodoro Session',
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: LumosTheme.navy),
            ),
            const SizedBox(height: 14),
            Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _studyMinCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Study (m)', border: OutlineInputBorder()),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _shortBreakCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Short (m)', border: OutlineInputBorder()),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _longBreakCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Long (m)', border: OutlineInputBorder()),
                  ),
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: TextField(
                    controller: _cyclesCtrl,
                    keyboardType: TextInputType.number,
                    decoration: const InputDecoration(labelText: 'Cycles', border: OutlineInputBorder()),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton(
                style: FilledButton.styleFrom(
                  backgroundColor: LumosTheme.navy,
                  foregroundColor: LumosTheme.white,
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                ),
                onPressed: () {
                  Navigator.pop(ctx);
                  widget.api.startSession(
                    sessionType: 'pomodoro',
                    studyMinutes: int.tryParse(_studyMinCtrl.text) ?? 25,
                    shortBreakMinutes: int.tryParse(_shortBreakCtrl.text) ?? 5,
                    longBreakMinutes: int.tryParse(_longBreakCtrl.text) ?? 15,
                    cyclesBeforeLongBreak: int.tryParse(_cyclesCtrl.text) ?? 4,
                  );
                },
                child: Text('Start Pomodoro'),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
