import 'dart:async';
import 'package:flutter/material.dart';

import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

/// Clock tab containing the live clock plus Stopwatch and Timer launch controls.
class ClockScreen extends StatefulWidget {
  final LumosApiService api;

  const ClockScreen({super.key, required this.api});

  @override
  State<ClockScreen> createState() => _ClockScreenState();
}

class _ClockScreenState extends State<ClockScreen> {
  late Timer _clockTimer;
  DateTime _now = DateTime.now();

  @override
  void initState() {
    super.initState();
    _clockTimer = Timer.periodic(const Duration(seconds: 1), (_) {
      if (mounted) setState(() => _now = DateTime.now());
    });
  }

  @override
  void dispose() {
    _clockTimer.cancel();
    super.dispose();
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
      await widget.api.deskTimerAction(
        'timer/start',
        body: {'duration_seconds': mins * 60, 'label': '${mins}m Timer'},
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final hh = _now.hour.toString().padLeft(2, '0');
    final mm = _now.minute.toString().padLeft(2, '0');
    final ss = _now.second.toString().padLeft(2, '0');

    return ListView(
      padding: const EdgeInsets.fromLTRB(18, 12, 18, 28),
      children: [
        Container(
          padding: const EdgeInsets.symmetric(vertical: 28, horizontal: 20),
          decoration: LumosTheme.softCard(color: LumosTheme.white),
          child: Column(
            children: [
              Text(
                '$hh:$mm:$ss',
                style: TextStyle(
                  fontSize: 48,
                  fontWeight: FontWeight.w800,
                  color: LumosTheme.navy,
                ),
              ),
              const SizedBox(height: 6),
              Text(
                '${_now.day}/${_now.month}/${_now.year}',
                style: TextStyle(fontSize: 14, color: LumosTheme.muted, fontWeight: FontWeight.w600),
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),
        Row(
          children: [
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(20),
                onTap: () => widget.api.deskTimerAction('stopwatch/start'),
                child: Container(
                  padding: const EdgeInsets.all(20),
                  decoration: LumosTheme.softCard(color: LumosTheme.skySoft),
                  child: Column(
                    children: [
                      Icon(Icons.timer_outlined, size: 36, color: LumosTheme.navy),
                      const SizedBox(height: 10),
                      Text(
                        'Stopwatch',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: LumosTheme.navy),
                      ),
                      const SizedBox(height: 4),
                      Text('Tap to start', style: TextStyle(fontSize: 12, color: LumosTheme.muted)),
                    ],
                  ),
                ),
              ),
            ),
            const SizedBox(width: 14),
            Expanded(
              child: InkWell(
                borderRadius: BorderRadius.circular(20),
                onTap: _openTimerDialog,
                child: Container(
                  padding: const EdgeInsets.all(20),
                  decoration: LumosTheme.softCard(color: LumosTheme.yellowSoft),
                  child: Column(
                    children: [
                      Icon(Icons.hourglass_bottom_rounded, size: 36, color: LumosTheme.navy),
                      const SizedBox(height: 10),
                      Text(
                        'Timer',
                        style: TextStyle(fontSize: 16, fontWeight: FontWeight.w800, color: LumosTheme.navy),
                      ),
                      const SizedBox(height: 4),
                      Text('Tap to set', style: TextStyle(fontSize: 12, color: LumosTheme.muted)),
                    ],
                  ),
                ),
              ),
            ),
          ],
        ),
      ],
    );
  }
}
