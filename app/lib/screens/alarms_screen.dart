import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class AlarmsScreen extends StatelessWidget {
  final LumosApiService api;

  const AlarmsScreen({super.key, required this.api});

  Future<void> _openEditor(BuildContext context, {AlarmItem? existing}) async {
    final labelCtrl = TextEditingController(text: existing?.label ?? 'Morning Focus');
    TimeOfDay selectedTime = const TimeOfDay(hour: 7, minute: 30);
    if (existing != null) {
      final parts = existing.timeHhmm.split(':');
      if (parts.length == 2) {
        selectedTime = TimeOfDay(
          hour: int.tryParse(parts[0]) ?? 7,
          minute: int.tryParse(parts[1]) ?? 30,
        );
      }
    }

    final ok = await showModalBottomSheet<bool>(
      context: context,
      isScrollControlled: true,
      backgroundColor: LumosTheme.bg,
      shape: const RoundedRectangleBorder(
        borderRadius: BorderRadius.vertical(top: Radius.circular(24)),
      ),
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setS) => Padding(
          padding: EdgeInsets.fromLTRB(20, 20, 20, MediaQuery.of(ctx).viewInsets.bottom + 24),
          child: Column(
            mainAxisSize: MainAxisSize.min,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                existing == null ? 'New Alarm' : 'Edit Alarm',
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: LumosTheme.navy),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: labelCtrl,
                decoration: InputDecoration(
                  labelText: 'Alarm label',
                  filled: true,
                  fillColor: LumosTheme.white,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(14),
                    borderSide: BorderSide.none,
                  ),
                ),
              ),
              const SizedBox(height: 12),
              SizedBox(
                width: double.infinity,
                child: OutlinedButton.icon(
                  onPressed: () async {
                    final picked = await showTimePicker(context: ctx, initialTime: selectedTime);
                    if (picked != null) setS(() => selectedTime = picked);
                  },
                  icon: const Icon(Icons.access_time),
                  label: Text(
                    'Time: ${selectedTime.hour.toString().padLeft(2, '0')}:${selectedTime.minute.toString().padLeft(2, '0')}',
                    style: const TextStyle(fontSize: 16, fontWeight: FontWeight.w700),
                  ),
                ),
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
                  onPressed: () => Navigator.pop(ctx, true),
                  child: Text(existing == null ? 'Add Alarm' : 'Save Changes'),
                ),
              ),
            ],
          ),
        ),
      ),
    );

    if (ok == true && labelCtrl.text.trim().isNotEmpty) {
      final hhmm =
          '${selectedTime.hour.toString().padLeft(2, '0')}:${selectedTime.minute.toString().padLeft(2, '0')}';
      if (existing == null) {
        await api.createAlarm(labelCtrl.text.trim(), hhmm);
      } else {
        await api.updateAlarm(existing.id, label: labelCtrl.text.trim(), timeHhmm: hhmm);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: LumosTheme.bg,
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _openEditor(context),
        icon: const Icon(Icons.alarm_add),
        label: const Text('Alarm'),
      ),
      body: AnimatedBuilder(
        animation: api,
        builder: (context, _) {
          final snap = api.snapshot ?? {};
          final alarms = ((snap['alarms'] as List<dynamic>?) ?? [])
              .map((e) => AlarmItem.fromJson(e as Map<String, dynamic>))
              .toList();

          if (alarms.isEmpty) {
            return const Center(
              child: Text(
                'No alarms yet.\nTap + Alarm to schedule one.',
                textAlign: TextAlign.center,
                style: TextStyle(color: LumosTheme.muted, fontSize: 15),
              ),
            );
          }

          final enabled = alarms.where((a) => a.enabled).toList();
          final nextAlarm = enabled.isNotEmpty ? enabled.first : alarms.first;
          final rest = alarms.where((a) => a.id != nextAlarm.id).toList();

          return ListView(
            padding: const EdgeInsets.fromLTRB(18, 10, 18, 90),
            children: [
              // Highlighted Next Alarm Card
              Container(
                padding: const EdgeInsets.all(20),
                decoration: LumosTheme.softCard(color: LumosTheme.yellowSoft, radius: 22),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          'NEXT ALARM',
                          style: TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w700,
                            color: LumosTheme.muted,
                            letterSpacing: 0.6,
                          ),
                        ),
                        Switch(
                          value: nextAlarm.enabled,
                          activeThumbColor: LumosTheme.navy,
                          onChanged: (v) => api.toggleAlarm(nextAlarm.id, v),
                        ),
                      ],
                    ),
                    Text(
                      nextAlarm.timeHhmm,
                      style: const TextStyle(
                        fontSize: 38,
                        fontWeight: FontWeight.w800,
                        color: LumosTheme.navy,
                      ),
                    ),
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        Text(
                          nextAlarm.label,
                          style: const TextStyle(
                            fontSize: 15,
                            fontWeight: FontWeight.w600,
                            color: LumosTheme.navy,
                          ),
                        ),
                        Row(
                          children: [
                            IconButton(
                              icon: const Icon(Icons.edit_outlined, size: 20, color: LumosTheme.navy),
                              onPressed: () => _openEditor(context, existing: nextAlarm),
                            ),
                            IconButton(
                              icon: const Icon(Icons.delete_outline, size: 20, color: LumosTheme.navy),
                              onPressed: () => api.deleteAlarm(nextAlarm.id),
                            ),
                          ],
                        ),
                      ],
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 14),
              ...rest.map(
                (a) => Container(
                  margin: const EdgeInsets.only(bottom: 10),
                  decoration: LumosTheme.softCard(color: LumosTheme.white),
                  child: ListTile(
                    contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
                    title: Text(
                      a.timeHhmm,
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.w800,
                        color: a.enabled ? LumosTheme.navy : LumosTheme.muted,
                      ),
                    ),
                    subtitle: Text(
                      a.label,
                      style: TextStyle(color: a.enabled ? LumosTheme.navy : LumosTheme.muted),
                    ),
                    trailing: Row(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        Switch(
                          value: a.enabled,
                          activeThumbColor: LumosTheme.navy,
                          onChanged: (v) => api.toggleAlarm(a.id, v),
                        ),
                        IconButton(
                          icon: const Icon(Icons.edit_outlined, size: 20, color: LumosTheme.navy),
                          onPressed: () => _openEditor(context, existing: a),
                        ),
                        IconButton(
                          icon: const Icon(Icons.delete_outline, size: 20, color: LumosTheme.navy),
                          onPressed: () => api.deleteAlarm(a.id),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ],
          );
        },
      ),
    );
  }
}
