class UserProfile {
  final int id;
  final String name;
  final bool normalPostureEnabled;
  final String uiTheme;
  final bool effectivePostureEnabled;
  final String? modeOverrideNote;

  UserProfile({
    required this.id,
    required this.name,
    required this.normalPostureEnabled,
    this.uiTheme = 'pastel',
    required this.effectivePostureEnabled,
    this.modeOverrideNote,
  });

  factory UserProfile.fromJson(Map<String, dynamic> json) {
    return UserProfile(
      id: json['id'] as int,
      name: json['name'] as String? ?? 'Student',
      normalPostureEnabled: json['normal_posture_enabled'] as bool? ?? true,
      uiTheme: json['ui_theme'] as String? ?? 'pastel',
      effectivePostureEnabled:
          json['effective_posture_enabled'] as bool? ?? true,
      modeOverrideNote: json['mode_override_note'] as String?,
    );
  }
}

class StudySessionItem {
  final int id;
  final String sessionType;
  final String status;
  final double elapsedSeconds;
  final double focusedSeconds;
  final double breakSeconds;
  final int completedCycles;
  final String startedAt;

  StudySessionItem({
    required this.id,
    required this.sessionType,
    required this.status,
    required this.elapsedSeconds,
    required this.focusedSeconds,
    required this.breakSeconds,
    required this.completedCycles,
    required this.startedAt,
  });

  factory StudySessionItem.fromJson(Map<String, dynamic> json) {
    return StudySessionItem(
      id: json['id'] as int,
      sessionType: json['session_type'] as String? ?? 'simple',
      status: json['status'] as String? ?? 'unknown',
      elapsedSeconds: (json['elapsed_seconds'] as num?)?.toDouble() ?? 0.0,
      focusedSeconds: (json['focused_seconds'] as num?)?.toDouble() ?? 0.0,
      breakSeconds: (json['break_seconds'] as num?)?.toDouble() ?? 0.0,
      completedCycles: json['completed_cycles'] as int? ?? 0,
      startedAt: json['started_at'] as String? ?? '',
    );
  }
}

class TaskItem {
  final int id;
  final String title;
  final String? description;
  final bool completed;
  final String priority;
  final String? dueAt;

  TaskItem({
    required this.id,
    required this.title,
    this.description,
    required this.completed,
    required this.priority,
    this.dueAt,
  });

  factory TaskItem.fromJson(Map<String, dynamic> json) {
    return TaskItem(
      id: json['id'] as int,
      title: json['title'] as String? ?? '',
      description: json['description'] as String?,
      completed: json['completed'] as bool? ?? false,
      priority: json['priority'] as String? ?? 'medium',
      dueAt: json['due_at'] as String?,
    );
  }
}

class AlarmItem {
  final int id;
  final String label;
  final String timeHhmm;
  final String repeatDays;
  final bool enabled;

  AlarmItem({
    required this.id,
    required this.label,
    required this.timeHhmm,
    required this.repeatDays,
    required this.enabled,
  });

  factory AlarmItem.fromJson(Map<String, dynamic> json) {
    return AlarmItem(
      id: json['id'] as int,
      label: json['label'] as String? ?? '',
      timeHhmm: json['time_hhmm'] as String? ?? '07:00',
      repeatDays: json['repeat_days'] as String? ?? '',
      enabled: json['enabled'] as bool? ?? true,
    );
  }
}

class ReminderItem {
  final int id;
  final String title;
  final String remindAt;
  final bool completed;

  ReminderItem({
    required this.id,
    required this.title,
    required this.remindAt,
    required this.completed,
  });

  factory ReminderItem.fromJson(Map<String, dynamic> json) {
    return ReminderItem(
      id: json['id'] as int,
      title: json['title'] as String? ?? '',
      remindAt: json['remind_at'] as String? ?? '',
      completed: json['completed'] as bool? ?? false,
    );
  }
}

class AnalyticsSummary {
  final int totalSessions;
  final double totalElapsedStudySeconds;
  final double totalFocusedSeconds;
  final double totalBreakSeconds;
  final double normalPresenceSeconds;
  final double? attentionPercent;
  final double? posturePercent;
  final double incorrectPostureSeconds;
  final double todayFocusedSeconds;
  final int todaySessions;

  AnalyticsSummary({
    required this.totalSessions,
    required this.totalElapsedStudySeconds,
    required this.totalFocusedSeconds,
    required this.totalBreakSeconds,
    required this.normalPresenceSeconds,
    this.attentionPercent,
    this.posturePercent,
    required this.incorrectPostureSeconds,
    required this.todayFocusedSeconds,
    required this.todaySessions,
  });

  factory AnalyticsSummary.fromJson(Map<String, dynamic> json) {
    return AnalyticsSummary(
      totalSessions: json['total_sessions'] as int? ?? 0,
      totalElapsedStudySeconds:
          (json['total_elapsed_study_seconds'] as num?)?.toDouble() ?? 0.0,
      totalFocusedSeconds:
          (json['total_focused_seconds'] as num?)?.toDouble() ?? 0.0,
      totalBreakSeconds:
          (json['total_break_seconds'] as num?)?.toDouble() ?? 0.0,
      normalPresenceSeconds:
          (json['normal_presence_seconds'] as num?)?.toDouble() ?? 0.0,
      attentionPercent: (json['attention_percent'] as num?)?.toDouble(),
      posturePercent: (json['posture_percent'] as num?)?.toDouble(),
      incorrectPostureSeconds:
          (json['incorrect_posture_seconds'] as num?)?.toDouble() ?? 0.0,
      todayFocusedSeconds:
          (json['today_focused_seconds'] as num?)?.toDouble() ?? 0.0,
      todaySessions: json['today_sessions'] as int? ?? 0,
    );
  }
}

class VisionObservation {
  final bool presence;
  final String postureState;
  final String? postureReason;
  final double postureQuality;
  final String attentionState;
  final String? attentionReason;
  final String? lastGesture;
  final String? lastGestureStatus;
  final double inferenceLatencyMs;
  final String? updatedAt;

  VisionObservation({
    required this.presence,
    required this.postureState,
    this.postureReason,
    required this.postureQuality,
    required this.attentionState,
    this.attentionReason,
    this.lastGesture,
    this.lastGestureStatus,
    required this.inferenceLatencyMs,
    this.updatedAt,
  });

  factory VisionObservation.fromJson(Map<String, dynamic> json) {
    return VisionObservation(
      presence: json['presence'] == true,
      postureState: (json['posture_state'] as String?) ?? 'unknown',
      postureReason: json['posture_reason'] as String?,
      postureQuality: (json['posture_quality'] as num?)?.toDouble() ?? 0.0,
      attentionState: (json['attention_state'] as String?) ?? 'unknown',
      attentionReason: json['attention_reason'] as String?,
      lastGesture: json['last_gesture'] as String?,
      lastGestureStatus: json['last_gesture_status'] as String?,
      inferenceLatencyMs:
          (json['inference_latency_ms'] as num?)?.toDouble() ?? 0.0,
      updatedAt: json['updated_at'] as String?,
    );
  }
}
