import 'package:flutter/material.dart';

import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

/// Full-screen Pomodoro / Study Timer override shown whenever a study or break session is active.
class StudyOverrideScreen extends StatelessWidget {
  final LumosApiService api;

  const StudyOverrideScreen({super.key, required this.api});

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

  String? _pauseDetail(Map<String, dynamic> snap, Map<String, dynamic> sess) {
    if (sess['mode'] != 'study' || sess['focus_active'] == true) return null;
    final pauseReason = (sess['pause_reason'] as String? ?? '').trim();
    if (pauseReason == 'user_paused') {
      return 'Session paused by user.';
    }
    if (snap['camera_connected'] == false) {
      return 'Camera disconnected — waiting for video feed.';
    }
    final vision = snap['vision'] as Map<String, dynamic>? ?? {};
    if (vision['presence'] != true) {
      return 'Person absent — return to your desk to resume.';
    }
    if (vision['posture_state'] == 'incorrect') {
      final r = (vision['posture_reason'] ?? 'sit upright').toString().replaceAll('_', ' ');
      return 'Bad posture detected: $r.';
    }
    if (vision['attention_state'] == 'inattentive') {
      final r = (vision['attention_reason'] ?? 'look toward desk').toString().replaceAll('_', ' ');
      return 'Attention lost: $r.';
    }
    if (vision['attention_state'] != 'attentive') {
      final r = (vision['attention_reason'] ?? 'face not visible').toString().replaceAll('_', ' ');
      return 'Attention paused: $r.';
    }
    if (vision['posture_state'] != 'correct') {
      final r = (vision['posture_reason'] ?? 'align shoulders').toString().replaceAll('_', ' ');
      return 'Posture check: $r.';
    }
    return 'Waiting for posture & attention conditions.';
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: api,
      builder: (context, _) {
        final snap = api.snapshot ?? {};
        final sess = snap['session'] as Map<String, dynamic>? ?? {};
        final active = sess['active_session'] as Map<String, dynamic>? ?? {};
        final mode = (sess['mode'] as String?) ?? 'study';
        final phase = (sess['current_phase'] as String?) ?? 'study';
        final sType = (active['session_type'] as String?) ?? 'simple';

        final focusedSec = (active['focused_seconds'] as num?)?.toDouble() ?? 0.0;
        final elapsedSec = (active['elapsed_seconds'] as num?)?.toDouble() ?? 0.0;
        final remaining = (sess['phase_remaining_seconds'] as num?)?.toDouble();
        final phaseElapsed = (sess['phase_elapsed_seconds'] as num?)?.toDouble() ?? 0.0;

        final totalCycles = (active['pomodoro_cycles_before_long_break'] as int?) ?? 4;
        final curCycle = ((active['completed_cycles'] as int?) ?? 0) + (mode == 'study' ? 1 : 0);

        double progress = 0.0;
        String mainTimer = _fmtSec(focusedSec);
        String timerLabel = 'Focused Study Time';
        if (remaining != null) {
          final total = (phaseElapsed + remaining).clamp(1.0, 999999.0);
          progress = (phaseElapsed / total).clamp(0.0, 1.0);
          mainTimer = _fmtSec(remaining);
          timerLabel = mode == 'break' ? 'Break Remaining' : 'Study Remaining';
        } else {
          progress = (focusedSec % 3600.0) / 3600.0;
        }

        String nextTitle = 'Open-ended Study';
        String nextSub = 'End anytime from below';
        if (sType == 'pomodoro') {
          if (mode == 'study') {
            final sb = active['pomodoro_short_break_minutes'] ?? 5;
            final lb = active['pomodoro_long_break_minutes'] ?? 15;
            final isLongNext = (((active['completed_cycles'] as int?) ?? 0) + 1) % totalCycles == 0;
            nextTitle = isLongNext ? 'Long Break ($lb min)' : 'Short Break ($sb min)';
            nextSub = remaining != null ? 'Starts in ${_fmtSec(remaining)}' : 'At phase end';
          } else {
            final st = active['pomodoro_study_minutes'] ?? 25;
            nextTitle = 'Next Study ($st min)';
            nextSub = remaining != null ? 'Starts in ${_fmtSec(remaining)}' : 'At break end';
          }
        }

        final pauseMsg = _pauseDetail(snap, sess);
        final phaseTitle = mode == 'study'
            ? 'Study Session'
            : (phase == 'long_break' ? 'Long Break' : 'Short Break');

        return Scaffold(
          backgroundColor: Colors.transparent,
          body: SafeArea(
            child: Stack(
              children: [
                ListView(
                  padding: const EdgeInsets.fromLTRB(20, 18, 20, 24),
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          phaseTitle,
                          style: TextStyle(
                            fontSize: 24,
                            fontWeight: FontWeight.w800,
                            color: LumosTheme.navy,
                          ),
                        ),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
                          decoration: BoxDecoration(
                            color: mode == 'study' ? LumosTheme.skySoft : LumosTheme.lavenderSoft,
                            borderRadius: BorderRadius.circular(14),
                          ),
                          child: Text(
                            sType == 'pomodoro'
                                ? 'Pomodoro • $curCycle/$totalCycles'
                                : 'Simple Study',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: LumosTheme.navy,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 22),

                    // Hero Circular Timer Card
                    Container(
                      padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 20),
                      decoration: LumosTheme.softCard(color: LumosTheme.white, radius: 24),
                      child: Column(
                        children: [
                          SizedBox(
                            width: 196,
                            height: 196,
                            child: Stack(
                              alignment: Alignment.center,
                              children: [
                                SizedBox(
                                  width: 196,
                                  height: 196,
                                  child: CircularProgressIndicator(
                                    value: progress,
                                    strokeWidth: 12,
                                    backgroundColor: LumosTheme.bg,
                                    valueColor: AlwaysStoppedAnimation<Color>(
                                      mode == 'study' ? LumosTheme.navy : const Color(0xFF7C3AED),
                                    ),
                                  ),
                                ),
                                Column(
                                  mainAxisSize: MainAxisSize.min,
                                  children: [
                                    Text(
                                      mainTimer,
                                      style: TextStyle(
                                        fontSize: 40,
                                        fontWeight: FontWeight.w800,
                                        color: LumosTheme.navy,
                                      ),
                                    ),
                                    Text(
                                      timerLabel,
                                      style: TextStyle(
                                        fontSize: 12,
                                        color: LumosTheme.muted,
                                      ),
                                    ),
                                  ],
                                ),
                              ],
                            ),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(height: 14),

                    // Next Break / Next Study + Session Time Row
                    Row(
                      children: [
                        Expanded(
                          child: Container(
                            padding: const EdgeInsets.all(16),
                            decoration: LumosTheme.softCard(
                              color: mode == 'study' ? LumosTheme.lavenderSoft : LumosTheme.skySoft,
                            ),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'UP NEXT',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.muted,
                                    letterSpacing: 0.6,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                Text(
                                  nextTitle,
                                  style: TextStyle(
                                    fontSize: 15,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.navy,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  nextSub,
                                  style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                                ),
                              ],
                            ),
                          ),
                        ),
                        const SizedBox(width: 12),
                        Expanded(
                          child: Container(
                            padding: const EdgeInsets.all(16),
                            decoration: LumosTheme.softCard(color: LumosTheme.mintSoft),
                            child: Column(
                              crossAxisAlignment: CrossAxisAlignment.start,
                              children: [
                                Text(
                                  'SESSION',
                                  style: TextStyle(
                                    fontSize: 11,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.muted,
                                    letterSpacing: 0.6,
                                  ),
                                ),
                                const SizedBox(height: 6),
                                Text(
                                  'Focused: ${_fmtSec(focusedSec)}',
                                  style: TextStyle(
                                    fontSize: 14,
                                    fontWeight: FontWeight.w700,
                                    color: LumosTheme.navy,
                                  ),
                                ),
                                const SizedBox(height: 4),
                                Text(
                                  'Elapsed: ${_fmtSec(elapsedSec)}',
                                  style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                                ),
                              ],
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 20),

                    SizedBox(
                      width: double.infinity,
                      height: 52,
                      child: FilledButton.icon(
                        style: FilledButton.styleFrom(
                          backgroundColor: LumosTheme.navy,
                          foregroundColor: LumosTheme.white,
                          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                        ),
                        onPressed: api.stopSession,
                        icon: Icon(Icons.stop_rounded),
                        label: Text('End Study Session', style: TextStyle(fontWeight: FontWeight.w700)),
                      ),
                    ),
                  ],
                ),

                // Automatic Focus Paused Pop-Up (dismisses automatically when conditions are met)
                if (pauseMsg != null)
                  Positioned.fill(
                    child: Container(
                      color: LumosTheme.navy.withValues(alpha: 0.35),
                      alignment: Alignment.center,
                      padding: const EdgeInsets.all(24),
                      child: Container(
                        padding: const EdgeInsets.all(22),
                        decoration: LumosTheme.softCard(color: LumosTheme.coralSoft, radius: 24),
                        child: Column(
                          mainAxisSize: MainAxisSize.min,
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Icon(Icons.pause_circle_filled_rounded, color: LumosTheme.navy, size: 28),
                                SizedBox(width: 10),
                                Text(
                                  'Focus Paused',
                                  style: TextStyle(
                                    fontSize: 20,
                                    fontWeight: FontWeight.w800,
                                    color: LumosTheme.navy,
                                  ),
                                ),
                              ],
                            ),
                            const SizedBox(height: 12),
                            Text(
                              pauseMsg,
                              style: TextStyle(
                                fontSize: 15,
                                fontWeight: FontWeight.w600,
                                color: LumosTheme.navy,
                              ),
                            ),
                            const SizedBox(height: 10),
                            Text(
                              'This alert will close and focus will resume automatically once posture and attention are restored.',
                              style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                            ),
                          ],
                        ),
                      ),
                    ),
                  ),
              ],
            ),
          ),
        );
      },
    );
  }
}
