import 'package:flutter/material.dart';

import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class StudyScreen extends StatefulWidget {
  final LumosApiService api;

  const StudyScreen({super.key, required this.api});

  @override
  State<StudyScreen> createState() => _StudyScreenState();
}

class _StudyScreenState extends State<StudyScreen> {
  final _studyMinCtrl = TextEditingController(text: '25');
  final _shortBreakCtrl = TextEditingController(text: '5');
  final _longBreakCtrl = TextEditingController(text: '15');
  final _cyclesCtrl = TextEditingController(text: '4');
  bool _busy = false;

  Future<void> _runSessionAction(Future<void> Function() action) async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      await action();
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Session action failed: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  void dispose() {
    _studyMinCtrl.dispose();
    _shortBreakCtrl.dispose();
    _longBreakCtrl.dispose();
    _cyclesCtrl.dispose();
    super.dispose();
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

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.api,
      builder: (context, _) {
        final snap = widget.api.snapshot;
        final mode = snap?['mode'] as String? ?? 'normal';
        final effPosture = snap?['effective_posture_enabled'] as bool? ?? false;
        final cameraConnected = snap?['camera_connected'] as bool? ?? false;
        final vision = widget.api.vision;
        final sessionInfo = snap?['session'] as Map<String, dynamic>? ?? {};
        final activeSession = sessionInfo['active_session'] as Map<String, dynamic>?;

        final present = vision?.presence == true;
        final postureState = (vision?.postureState ?? 'unknown').toUpperCase();
        final attentionState = (vision?.attentionState ?? 'unknown').toUpperCase();
        final postureReason = vision?.postureReason;
        final attentionReason = vision?.attentionReason;
        final lastGesture = vision?.lastGesture;

        String overrideNote = 'Normal mode: posture follows Settings or fist gesture.';
        if (mode == 'study') {
          overrideNote = 'Study mode override: Posture & Attention are FORCED ON.';
        } else if (mode == 'break') {
          overrideNote = 'Break mode override: Posture & Attention are FORCED OFF.';
        }

        return RefreshIndicator(
          onRefresh: widget.api.fetchSnapshot,
          child: ListView(
            padding: const EdgeInsets.fromLTRB(18, 10, 18, 28),
            children: [
              // Mode & Posture Status Card
              Container(
                padding: const EdgeInsets.all(16),
                decoration: LumosTheme.softCard(
                  color: mode == 'study'
                      ? LumosTheme.skySoft
                      : (mode == 'break' ? LumosTheme.lavenderSoft : LumosTheme.mintSoft),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          '${mode[0].toUpperCase()}${mode.substring(1)} Mode',
                          style: TextStyle(
                            fontSize: 18,
                            fontWeight: FontWeight.w800,
                            color: LumosTheme.navy,
                          ),
                        ),
                        Container(
                          padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 4),
                          decoration: BoxDecoration(
                            color: LumosTheme.white,
                            borderRadius: BorderRadius.circular(12),
                          ),
                          child: Text(
                            'Posture ${effPosture ? 'ON' : 'OFF'}',
                            style: TextStyle(
                              fontSize: 12,
                              fontWeight: FontWeight.w700,
                              color: LumosTheme.navy,
                            ),
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 6),
                    Text(
                      overrideNote,
                      style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 14),

              // Live Desk Observations
              Container(
                padding: const EdgeInsets.all(16),
                decoration: LumosTheme.softCard(color: LumosTheme.white),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          'LIVE OBSERVATIONS',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: LumosTheme.muted,
                            letterSpacing: 0.6,
                          ),
                        ),
                        Text(
                          cameraConnected ? 'Camera Live' : 'Camera Offline',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: cameraConnected ? LumosTheme.navy : LumosTheme.coral,
                          ),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    Row(
                      children: [
                        _pill('Presence', present ? 'Present' : 'Absent',
                            present ? LumosTheme.mintSoft : LumosTheme.bg),
                        const SizedBox(width: 8),
                        _pill('Posture', postureState,
                            postureState == 'CORRECT'
                                ? LumosTheme.mintSoft
                                : (postureState == 'INCORRECT' ? LumosTheme.coralSoft : LumosTheme.bg)),
                        const SizedBox(width: 8),
                        _pill('Attention', attentionState,
                            attentionState == 'ATTENTIVE'
                                ? LumosTheme.skySoft
                                : (attentionState == 'INATTENTIVE' ? LumosTheme.yellowSoft : LumosTheme.bg)),
                      ],
                    ),
                    if ((postureState == 'INCORRECT' && postureReason != null && postureReason.isNotEmpty) ||
                        (attentionState == 'INATTENTIVE' && attentionReason != null && attentionReason.isNotEmpty) ||
                        (lastGesture != null && lastGesture.isNotEmpty)) ...[
                      const SizedBox(height: 8),
                      Wrap(
                        spacing: 8,
                        runSpacing: 4,
                        children: [
                          if (postureState == 'INCORRECT' && postureReason != null && postureReason.isNotEmpty)
                            Text(
                              'Posture: ${postureReason.replaceAll('_', ' ')}',
                              style: TextStyle(fontSize: 11, color: LumosTheme.muted),
                            ),
                          if (attentionState == 'INATTENTIVE' && attentionReason != null && attentionReason.isNotEmpty)
                            Text(
                              'Attention: ${attentionReason.replaceAll('_', ' ')}',
                              style: TextStyle(fontSize: 11, color: LumosTheme.muted),
                            ),
                          if (lastGesture != null && lastGesture.isNotEmpty)
                            Text(
                              'Last gesture: ${lastGesture.replaceAll('_', ' ')}',
                              style: TextStyle(fontSize: 11, color: LumosTheme.muted),
                            ),
                        ],
                      ),
                    ],
                  ],
                ),
              ),
              const SizedBox(height: 14),

              // Active Session or Start Controls
              Container(
                padding: const EdgeInsets.all(18),
                decoration: LumosTheme.softCard(color: LumosTheme.peachSoft),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    if (activeSession != null && mode != 'normal') ...[
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Text(
                            (sessionInfo['current_phase'] ?? 'study')
                                .toString()
                                .replaceAll('_', ' ')
                                .toUpperCase(),
                            style: TextStyle(
                              fontWeight: FontWeight.w800,
                              color: LumosTheme.navy,
                            ),
                          ),
                          Text(
                            'Elapsed: ${_fmtSec(activeSession['elapsed_seconds'] as num?)}',
                            style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Text(
                        mode == 'break' && sessionInfo['phase_remaining_seconds'] != null
                            ? _fmtSec(sessionInfo['phase_remaining_seconds'] as num?)
                            : _fmtSec(activeSession['focused_seconds'] as num?),
                        style: TextStyle(
                          fontSize: 44,
                          fontWeight: FontWeight.w800,
                          color: LumosTheme.navy,
                        ),
                      ),
                      Text(
                        mode == 'break' ? 'Break remaining' : 'Focused study time',
                        style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                      ),
                      const SizedBox(height: 12),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(12),
                        decoration: LumosTheme.softCard(
                          color: sessionInfo['focus_active'] == true
                              ? LumosTheme.mintSoft
                              : LumosTheme.yellowSoft,
                          radius: 14,
                        ),
                        child: Text(
                          mode == 'break'
                              ? 'Break mode: posture & attention paused'
                              : (sessionInfo['focus_active'] == true
                                  ? 'FOCUS ACTIVE — All 4 conditions met'
                                  : 'PAUSED: ${(sessionInfo['pause_reason'] ?? 'waiting').toString().replaceAll('_', ' ')}'),
                          style: TextStyle(
                            fontWeight: FontWeight.w700,
                            fontSize: 13,
                            color: LumosTheme.navy,
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton.icon(
                          style: FilledButton.styleFrom(
                            backgroundColor: LumosTheme.navy,
                            foregroundColor: LumosTheme.white,
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                          ),
                          onPressed: _busy ? null : () => _runSessionAction(widget.api.stopSession),
                          icon: Icon(Icons.stop_rounded),
                          label: Text('Stop Study Session'),
                        ),
                      ),
                    ] else ...[
                      Text(
                        'Start a Study Session',
                        style: TextStyle(
                          fontSize: 17,
                          fontWeight: FontWeight.w700,
                          color: LumosTheme.navy,
                        ),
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
                          onPressed: _busy
                              ? null
                              : () => _runSessionAction(
                                    () => widget.api.startSession(sessionType: 'simple'),
                                  ),
                          icon: Icon(Icons.play_arrow_rounded),
                          label: Text('Start Simple Study'),
                        ),
                      ),
                      const SizedBox(height: 16),
                      Row(
                        mainAxisAlignment: MainAxisAlignment.spaceBetween,
                        children: [
                          Text(
                            'Pomodoro Setup',
                            style: TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                          ),
                          Wrap(
                            spacing: 6,
                            children: [
                              ActionChip(
                                label: Text('25/5'),
                                onPressed: () {
                                  _studyMinCtrl.text = '25';
                                  _shortBreakCtrl.text = '5';
                                },
                              ),
                              ActionChip(
                                label: Text('50/10'),
                                onPressed: () {
                                  _studyMinCtrl.text = '50';
                                  _shortBreakCtrl.text = '10';
                                },
                              ),
                            ],
                          ),
                        ],
                      ),
                      const SizedBox(height: 10),
                      Row(
                        children: [
                          Expanded(child: _numField(_studyMinCtrl, 'Study')),
                          const SizedBox(width: 8),
                          Expanded(child: _numField(_shortBreakCtrl, 'Short')),
                          const SizedBox(width: 8),
                          Expanded(child: _numField(_longBreakCtrl, 'Long')),
                          const SizedBox(width: 8),
                          Expanded(child: _numField(_cyclesCtrl, 'Cycles')),
                        ],
                      ),
                      const SizedBox(height: 12),
                      SizedBox(
                        width: double.infinity,
                        child: FilledButton.tonalIcon(
                          style: FilledButton.styleFrom(
                            backgroundColor: LumosTheme.white,
                            foregroundColor: LumosTheme.navy,
                            shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                          ),
                          onPressed: _busy
                              ? null
                              : () => _runSessionAction(
                                    () => widget.api.startSession(
                                      sessionType: 'pomodoro',
                                      studyMinutes: int.tryParse(_studyMinCtrl.text) ?? 25,
                                      shortBreakMinutes: int.tryParse(_shortBreakCtrl.text) ?? 5,
                                      longBreakMinutes: int.tryParse(_longBreakCtrl.text) ?? 15,
                                      cyclesBeforeLongBreak: int.tryParse(_cyclesCtrl.text) ?? 4,
                                    ),
                                  ),
                          icon: Icon(Icons.timer_outlined),
                          label: Text('Start Pomodoro'),
                        ),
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

  Widget _numField(TextEditingController ctrl, String label) {
    return TextField(
      controller: ctrl,
      keyboardType: TextInputType.number,
      decoration: InputDecoration(
        labelText: label,
        filled: true,
        fillColor: LumosTheme.white,
        isDense: true,
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(12),
          borderSide: BorderSide.none,
        ),
      ),
    );
  }

  Widget _pill(String label, String value, Color bg) {
    return Expanded(
      child: Container(
        padding: const EdgeInsets.symmetric(vertical: 10, horizontal: 6),
        decoration: LumosTheme.softCard(color: bg, radius: 14),
        child: Column(
          children: [
            Text(label, style: TextStyle(fontSize: 11, color: LumosTheme.muted)),
            const SizedBox(height: 4),
            Text(
              value,
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: TextStyle(fontSize: 11, fontWeight: FontWeight.w800, color: LumosTheme.navy),
            ),
          ],
        ),
      ),
    );
  }
}
