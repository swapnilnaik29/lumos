import 'dart:async';
import 'package:flutter/material.dart';

import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

/// Full-screen dedicated overlay shown whenever a Stopwatch or Timer is active.
class DeskTimerOverrideScreen extends StatefulWidget {
  final LumosApiService api;

  const DeskTimerOverrideScreen({super.key, required this.api});

  @override
  State<DeskTimerOverrideScreen> createState() => _DeskTimerOverrideScreenState();
}

class _DeskTimerOverrideScreenState extends State<DeskTimerOverrideScreen> {
  late Timer _ticker;
  int _tickOffset = 0;
  String _lastSnapshotState = '';

  @override
  void initState() {
    super.initState();
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) {
      if (!mounted) return;
      final dt = widget.api.snapshot?['desk_timer'] as Map<String, dynamic>?;
      final sw = dt?['stopwatch'] as Map<String, dynamic>?;
      final tm = dt?['timer'] as Map<String, dynamic>?;
      final tmRunning = tm?['state'] == 'running';
      final swRunning = sw?['state'] == 'running';
      if (tmRunning) {
        final baseRem = ((tm?['remaining_seconds'] as num?) ?? 0).toInt();
        if (baseRem - _tickOffset <= 1) {
          widget.api.fetchSnapshot();
        }
      }
      setState(() {
        if (tmRunning || swRunning) {
          _tickOffset++;
        } else {
          _tickOffset = 0;
        }
      });
    });
  }

  @override
  void dispose() {
    _ticker.cancel();
    super.dispose();
  }

  String _fmt(int sec) {
    final total = sec.clamp(0, 999999);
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
        final dt = widget.api.snapshot?['desk_timer'] as Map<String, dynamic>? ?? {};
        final sw = dt['stopwatch'] as Map<String, dynamic>? ?? {};
        final tm = dt['timer'] as Map<String, dynamic>? ?? {};
        final tmState = (tm['state'] as String?) ?? 'idle';
        final swState = (sw['state'] as String?) ?? 'idle';
        final isTimer = tmState == 'running' || tmState == 'paused' || tmState == 'finished';

        final stateSig = isTimer ? 'tm:$tmState:${tm['remaining_seconds']}' : 'sw:$swState:${sw['elapsed_seconds']}';
        if (stateSig != _lastSnapshotState) {
          _lastSnapshotState = stateSig;
          _tickOffset = 0;
        }

        final title = isTimer ? ((tm['label'] as String?) ?? 'TIMER').toUpperCase() : 'STOPWATCH';
        final stateText = isTimer
            ? (tmState == 'finished' ? "TIME'S UP!" : tmState.toUpperCase())
            : swState.toUpperCase();

        final dur = ((tm['duration_seconds'] as num?)?.toDouble() ?? 1.0).clamp(1.0, 999999.0);
        final baseVal = isTimer
            ? ((tm['remaining_seconds'] as num?)?.toInt() ?? 0)
            : ((sw['elapsed_seconds'] as num?)?.toInt() ?? 0);
        final displaySec = isTimer
            ? (tmState == 'running' ? (baseVal - _tickOffset).clamp(0, 999999) : baseVal)
            : (swState == 'running' ? baseVal + _tickOffset : baseVal);

        final bgCol = isTimer
            ? (tmState == 'finished' ? LumosTheme.coralSoft : LumosTheme.yellowSoft)
            : LumosTheme.skySoft;

        return Scaffold(
          backgroundColor: Colors.transparent,
          body: SafeArea(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Container(
                width: double.infinity,
                padding: const EdgeInsets.all(28),
                decoration: LumosTheme.softCard(color: bgCol),
                child: Column(
                  mainAxisAlignment: MainAxisAlignment.center,
                  children: [
                    Icon(
                      isTimer ? Icons.hourglass_bottom_rounded : Icons.timer_outlined,
                      size: 48,
                      color: LumosTheme.navy,
                    ),
                    const SizedBox(height: 12),
                    Text(
                      '$title  •  $stateText',
                      style: TextStyle(
                        fontSize: 14,
                        fontWeight: FontWeight.w800,
                        letterSpacing: 1.2,
                        color: LumosTheme.muted,
                      ),
                    ),
                    const SizedBox(height: 18),
                    Text(
                      _fmt(displaySec),
                      style: TextStyle(
                        fontSize: 64,
                        fontWeight: FontWeight.w800,
                        color: LumosTheme.navy,
                      ),
                    ),
                    if (isTimer && tmState != 'finished') ...[
                      const SizedBox(height: 20),
                      ClipRRect(
                        borderRadius: BorderRadius.circular(8),
                        child: LinearProgressIndicator(
                          value: (displaySec / dur).clamp(0.0, 1.0),
                          minHeight: 10,
                          backgroundColor: LumosTheme.white,
                          valueColor: AlwaysStoppedAnimation<Color>(LumosTheme.navy),
                        ),
                      ),
                    ],
                    const SizedBox(height: 36),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        if (!(isTimer && tmState == 'finished'))
                          FilledButton.icon(
                            style: FilledButton.styleFrom(
                              backgroundColor: LumosTheme.navy,
                              foregroundColor: Colors.white,
                              padding: const EdgeInsets.symmetric(horizontal: 24, vertical: 14),
                            ),
                            onPressed: () {
                              if (isTimer) {
                                widget.api.deskTimerAction(tmState == 'running' ? 'timer/pause' : 'timer/resume');
                              } else {
                                widget.api.deskTimerAction(swState == 'running' ? 'stopwatch/pause' : 'stopwatch/resume');
                              }
                            },
                            icon: Icon(
                              (isTimer ? tmState == 'running' : swState == 'running')
                                  ? Icons.pause_rounded
                                  : Icons.play_arrow_rounded,
                            ),
                            label: Text(
                              (isTimer ? tmState == 'running' : swState == 'running') ? 'Pause' : 'Resume',
                            ),
                          ),
                        const SizedBox(width: 14),
                        OutlinedButton.icon(
                          style: OutlinedButton.styleFrom(
                            foregroundColor: LumosTheme.navy,
                            padding: const EdgeInsets.symmetric(horizontal: 22, vertical: 14),
                          ),
                          onPressed: () {
                            widget.api.deskTimerAction(isTimer ? 'timer/cancel' : 'stopwatch/reset');
                          },
                          icon: Icon(isTimer ? Icons.close_rounded : Icons.stop_rounded),
                          label: Text(isTimer ? 'Cancel' : 'Stop'),
                        ),
                      ],
                    ),
                  ],
                ),
              ),
            ),
          ),
        );
      },
    );
  }
}
