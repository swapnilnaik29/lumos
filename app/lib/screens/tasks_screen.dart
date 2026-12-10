import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class TasksScreen extends StatelessWidget {
  final LumosApiService api;

  const TasksScreen({super.key, required this.api});

  Future<void> _openEditor(BuildContext context, {TaskItem? existing}) async {
    final ctrl = TextEditingController(text: existing?.title ?? '');
    String priority = existing?.priority ?? 'medium';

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
                existing == null ? 'New Task' : 'Edit Task',
                style: const TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: LumosTheme.navy),
              ),
              const SizedBox(height: 14),
              TextField(
                controller: ctrl,
                decoration: InputDecoration(
                  labelText: 'Task title',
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
                children: ['low', 'medium', 'high'].map((p) {
                  final selected = priority == p;
                  final chipCol = p == 'high'
                      ? LumosTheme.coralSoft
                      : (p == 'medium' ? LumosTheme.yellowSoft : LumosTheme.mintSoft);
                  return Padding(
                    padding: const EdgeInsets.only(right: 8),
                    child: ChoiceChip(
                      label: Text(p.toUpperCase()),
                      selected: selected,
                      selectedColor: chipCol,
                      onSelected: (_) => setS(() => priority = p),
                    ),
                  );
                }).toList(),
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
                  child: Text(existing == null ? 'Add Task' : 'Save Changes'),
                ),
              ),
            ],
          ),
        ),
      ),
    );

    if (ok == true && ctrl.text.trim().isNotEmpty) {
      if (existing == null) {
        await api.createTask(ctrl.text.trim(), priority: priority);
      } else {
        await api.updateTask(existing.id, title: ctrl.text.trim(), priority: priority);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: LumosTheme.bg,
      floatingActionButton: FloatingActionButton.extended(
        onPressed: () => _openEditor(context),
        icon: const Icon(Icons.add),
        label: const Text('Task'),
      ),
      body: AnimatedBuilder(
        animation: api,
        builder: (context, _) {
          final snap = api.snapshot ?? {};
          final tasks = ((snap['tasks'] as List<dynamic>?) ?? [])
              .map((e) => TaskItem.fromJson(e as Map<String, dynamic>))
              .toList();
          final done = tasks.where((t) => t.completed).length;

          return ListView(
            padding: const EdgeInsets.fromLTRB(18, 10, 18, 90),
            children: [
              // Minimal Progress Card
              Container(
                padding: const EdgeInsets.all(16),
                decoration: LumosTheme.softCard(color: LumosTheme.mintSoft),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Row(
                      mainAxisAlignment: MainAxisAlignment.spaceBetween,
                      children: [
                        const Text(
                          "Today's Progress",
                          style: TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                        ),
                        Text(
                          '$done / ${tasks.length}',
                          style: const TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                        ),
                      ],
                    ),
                    const SizedBox(height: 10),
                    ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: LinearProgressIndicator(
                        minHeight: 8,
                        value: tasks.isEmpty ? 0 : done / tasks.length,
                        backgroundColor: LumosTheme.white,
                        valueColor: const AlwaysStoppedAnimation<Color>(LumosTheme.navy),
                      ),
                    ),
                  ],
                ),
              ),
              const SizedBox(height: 14),
              if (tasks.isEmpty)
                const Padding(
                  padding: EdgeInsets.only(top: 48),
                  child: Center(
                    child: Text(
                      'No tasks yet.\nTap + Task to add one.',
                      textAlign: TextAlign.center,
                      style: TextStyle(color: LumosTheme.muted, fontSize: 15),
                    ),
                  ),
                )
              else
                ...tasks.map((t) {
                  final pCol = t.priority == 'high'
                      ? LumosTheme.coralSoft
                      : (t.priority == 'medium' ? LumosTheme.yellowSoft : LumosTheme.mintSoft);
                  return Container(
                    margin: const EdgeInsets.only(bottom: 10),
                    decoration: LumosTheme.softCard(
                      color: t.completed ? const Color(0xFFF0EEE8) : LumosTheme.white,
                    ),
                    child: ListTile(
                      contentPadding: const EdgeInsets.symmetric(horizontal: 14, vertical: 4),
                      leading: Checkbox(
                        value: t.completed,
                        activeColor: LumosTheme.navy,
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(6)),
                        onChanged: (v) => api.toggleTask(t.id, v ?? false),
                      ),
                      title: Text(
                        t.title,
                        style: TextStyle(
                          fontWeight: FontWeight.w600,
                          color: t.completed ? LumosTheme.muted : LumosTheme.navy,
                          decoration: t.completed ? TextDecoration.lineThrough : null,
                        ),
                      ),
                      subtitle: Padding(
                        padding: const EdgeInsets.only(top: 4),
                        child: Align(
                          alignment: Alignment.centerLeft,
                          child: Container(
                            padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                            decoration: BoxDecoration(
                              color: pCol,
                              borderRadius: BorderRadius.circular(8),
                            ),
                            child: Text(
                              t.priority.toUpperCase(),
                              style: const TextStyle(
                                fontSize: 10,
                                fontWeight: FontWeight.w700,
                                color: LumosTheme.navy,
                              ),
                            ),
                          ),
                        ),
                      ),
                      trailing: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          IconButton(
                            icon: const Icon(Icons.edit_outlined, size: 20, color: LumosTheme.navy),
                            onPressed: () => _openEditor(context, existing: t),
                          ),
                          IconButton(
                            icon: const Icon(Icons.delete_outline, size: 20, color: LumosTheme.navy),
                            onPressed: () => api.deleteTask(t.id),
                          ),
                        ],
                      ),
                    ),
                  );
                }),
            ],
          );
        },
      ),
    );
  }
}
