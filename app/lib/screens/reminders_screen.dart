import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class RemindersScreen extends StatelessWidget {
  final LumosApiService api;

  const RemindersScreen({super.key, required this.api});

  Future<void> _openEditor(BuildContext context, {ReminderItem? existing}) async {
    final titleCtrl = TextEditingController(text: existing?.title ?? '');
    DateTime pickedDate = existing != null
        ? (DateTime.tryParse(existing.remindAt)?.toLocal() ?? DateTime.now().add(const Duration(minutes: 30)))
        : DateTime.now().add(const Duration(minutes: 30));

    final saved = await showModalBottomSheet<bool>(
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
                existing == null ? 'New Reminder' : 'Edit Reminder',
                style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: LumosTheme.navy),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: titleCtrl,
                maxLength: 1000,
                maxLines: 3,
                minLines: 1,
                decoration: InputDecoration(
                  labelText: 'Reminder text',
                  filled: true,
                  fillColor: LumosTheme.white,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(14),
                    borderSide: BorderSide.none,
                  ),
                ),
              ),
              const SizedBox(height: 12),
              Row(
                children: [
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: () async {
                        final d = await showDatePicker(
                          context: ctx,
                          initialDate: pickedDate,
                          firstDate: DateTime.now().subtract(const Duration(days: 1)),
                          lastDate: DateTime.now().add(const Duration(days: 365)),
                        );
                        if (d != null) {
                          setS(() {
                            pickedDate = DateTime(d.year, d.month, d.day, pickedDate.hour, pickedDate.minute);
                          });
                        }
                      },
                      icon: Icon(Icons.calendar_today_outlined, size: 16),
                      label: Text('${pickedDate.day}/${pickedDate.month}/${pickedDate.year}'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: OutlinedButton.icon(
                      onPressed: () async {
                        final t = await showTimePicker(
                          context: ctx,
                          initialTime: TimeOfDay.fromDateTime(pickedDate),
                        );
                        if (t != null) {
                          setS(() {
                            pickedDate = DateTime(pickedDate.year, pickedDate.month, pickedDate.day, t.hour, t.minute);
                          });
                        }
                      },
                      icon: Icon(Icons.access_time, size: 16),
                      label: Text(
                        '${pickedDate.hour.toString().padLeft(2, '0')}:${pickedDate.minute.toString().padLeft(2, '0')}',
                      ),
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
                  onPressed: () => Navigator.pop(ctx, true),
                  child: Text(existing == null ? 'Add Reminder' : 'Save Changes'),
                ),
              ),
            ],
          ),
        ),
      ),
    );

    if (saved == true && titleCtrl.text.trim().isNotEmpty) {
      if (existing == null) {
        await api.createReminder(titleCtrl.text.trim(), pickedDate);
      } else {
        await api.updateReminder(existing.id, title: titleCtrl.text.trim(), remindAtLocal: pickedDate);
      }
    }
  }

  String _fmtDate(String iso) {
    try {
      final dt = DateTime.parse(iso).toLocal();
      final hh = dt.hour.toString().padLeft(2, '0');
      final mm = dt.minute.toString().padLeft(2, '0');
      return '${dt.day}/${dt.month} • $hh:$mm';
    } catch (_) {
      return iso;
    }
  }

  @override
  Widget build(BuildContext context) {
    final pastels = [LumosTheme.lavenderSoft, LumosTheme.peachSoft, LumosTheme.skySoft];

    return Scaffold(
      backgroundColor: Colors.transparent,
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _openEditor(context),
        icon: Icon(Icons.add),
        label: Text('Reminder'),
      ),
      body: AnimatedBuilder(
        animation: api,
        builder: (context, _) {
          final snap = api.snapshot ?? {};
          final reminders = ((snap['reminders'] as List<dynamic>?) ?? [])
              .map((e) => ReminderItem.fromJson(e as Map<String, dynamic>))
              .toList();

          if (reminders.isEmpty) {
            return Center(
              child: Text(
                'No reminders yet.\nTap + Reminder to schedule one.',
                textAlign: TextAlign.center,
                style: TextStyle(color: LumosTheme.muted, fontSize: 15),
              ),
            );
          }

          return ListView.separated(
            padding: const EdgeInsets.fromLTRB(18, 12, 18, 90),
            itemCount: reminders.length,
            separatorBuilder: (_, __) => const SizedBox(height: 12),
            itemBuilder: (ctx, i) {
              final r = reminders[i];
              final cardCol = r.completed ? LumosTheme.white : pastels[i % pastels.length];
              return Container(
                decoration: LumosTheme.softCard(color: cardCol),
                child: ListTile(
                  contentPadding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
                  leading: IconButton(
                    icon: Icon(
                      r.completed ? Icons.check_circle_rounded : Icons.radio_button_unchecked,
                      color: r.completed ? LumosTheme.muted : LumosTheme.navy,
                    ),
                    onPressed: () => api.toggleReminder(r.id, !r.completed),
                  ),
                  title: Text(
                    r.title,
                    maxLines: 3,
                    overflow: TextOverflow.ellipsis,
                    style: TextStyle(
                      fontWeight: FontWeight.w700,
                      color: r.completed ? LumosTheme.muted : LumosTheme.navy,
                      decoration: r.completed ? TextDecoration.lineThrough : null,
                    ),
                  ),
                  subtitle: Text(
                    '${_fmtDate(r.remindAt)}  •  ${r.completed ? 'Completed' : 'Upcoming'}',
                    style: TextStyle(color: LumosTheme.muted, fontSize: 12),
                  ),
                  trailing: Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      IconButton(
                        icon: Icon(Icons.edit_outlined, size: 20, color: LumosTheme.navy),
                        onPressed: () => _openEditor(context, existing: r),
                      ),
                      IconButton(
                        icon: Icon(Icons.delete_outline, size: 20, color: LumosTheme.navy),
                        onPressed: () => api.deleteReminder(r.id),
                      ),
                    ],
                  ),
                ),
              );
            },
          );
        },
      ),
    );
  }
}
