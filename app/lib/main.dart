import 'package:flutter/material.dart';

import 'screens/alarms_screen.dart';
import 'screens/analytics_screen.dart';
import 'screens/dashboard_screen.dart';
import 'screens/desk_timer_override_screen.dart';
import 'screens/pairing_screen.dart';
import 'screens/reminders_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/study_override_screen.dart';
import 'screens/study_screen.dart';
import 'screens/tasks_screen.dart';
import 'services/lumos_api_service.dart';
import 'services/voice/alarm_player_service.dart';
import 'services/voice/posture_cue_service.dart';
import 'services/voice/voice_session_manager.dart';
import 'theme/lumos_theme.dart';
import 'widgets/bumblebee_indicator.dart';
import 'widgets/theme_backdrop.dart';

void main() {
  runApp(const LumosApp());
}

class LumosApp extends StatefulWidget {
  final bool autoConnect;

  const LumosApp({super.key, this.autoConnect = true});

  @override
  State<LumosApp> createState() => _LumosAppState();
}

class _LumosAppState extends State<LumosApp> {
  final LumosApiService _api = LumosApiService();

  @override
  void initState() {
    super.initState();
    if (widget.autoConnect) {
      _api.init();
    }
  }

  @override
  void dispose() {
    _api.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _api,
      builder: (context, _) {
        final themeKey = _api.uiTheme;
        LumosTheme.setActive(themeKey);
        return MaterialApp(
          title: 'LUMOS',
          debugShowCheckedModeBanner: false,
          theme: LumosTheme.build(themeKey),
          home: LumosShell(api: _api),
        );
      },
    );
  }
}

class LumosShell extends StatefulWidget {
  final LumosApiService? api;
  final bool autoConnect;

  const LumosShell({super.key, this.api, this.autoConnect = true});

  @override
  State<LumosShell> createState() => _LumosShellState();
}

class _LumosShellState extends State<LumosShell> with WidgetsBindingObserver {
  late final LumosApiService _api;
  late final VoiceSessionManager _voice;
  late final AlarmPlayerService _alarmPlayer;
  late final PostureCueService _postureCues;
  late final bool _ownsApi;
  final PageController _pageController = PageController();
  int _tabIndex = 0;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    if (widget.api != null) {
      _api = widget.api!;
      _ownsApi = false;
    } else {
      _api = LumosApiService();
      _ownsApi = true;
      if (widget.autoConnect) {
        _api.init();
      }
    }
    _voice = VoiceSessionManager(api: _api);
    _alarmPlayer = AlarmPlayerService(api: _api);
    _postureCues = PostureCueService(
      api: _api,
      isBusy: () => _voice.isActive || _alarmPlayer.isRinging,
    );
    if (widget.autoConnect) {
      WidgetsBinding.instance.addPostFrameCallback((_) {
        _voice.initWakeWordOnStartup();
      });
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.detached) {
      _voice.cleanupOnExit();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _postureCues.dispose();
    _alarmPlayer.dispose();
    _voice.cleanupOnExit();
    _voice.dispose();
    _pageController.dispose();
    if (_ownsApi) {
      _api.dispose();
    }
    super.dispose();
  }

  void _selectTab(int index) {
    setState(() => _tabIndex = index);
    _pageController.animateToPage(
      index,
      duration: const Duration(milliseconds: 260),
      curve: Curves.easeOutCubic,
    );
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: _api,
      builder: (context, _) {
        final themeKey = _api.uiTheme;
        LumosTheme.setActive(themeKey);

        final registered = _api.snapshot?['registered'] as bool?;
        if (registered == false) {
          return ThemeBackdrop(
            themeName: themeKey,
            child: PairingScreen(
              api: _api,
              onPaired: () => _api.fetchSnapshot(),
            ),
          );
        }

        final mode = _api.snapshot?['mode'] as String? ?? 'normal';
        final activeSess = (_api.snapshot?['session'] as Map<String, dynamic>?)?['active_session'];
        if ((mode == 'study' || mode == 'break') && activeSess != null) {
          return ThemeBackdrop(
            themeName: themeKey,
            child: Stack(
              children: [
                StudyOverrideScreen(api: _api),
                BumblebeeIndicator(voice: _voice),
              ],
            ),
          );
        }

        final dt = _api.snapshot?['desk_timer'] as Map<String, dynamic>? ?? {};
        final swState = (dt['stopwatch'] as Map<String, dynamic>?)?['state'] as String? ?? 'idle';
        final tmState = (dt['timer'] as Map<String, dynamic>?)?['state'] as String? ?? 'idle';
        final deskTimerActive = swState == 'running' ||
            swState == 'paused' ||
            tmState == 'running' ||
            tmState == 'paused' ||
            tmState == 'finished';
        if (deskTimerActive) {
          return ThemeBackdrop(
            themeName: themeKey,
            child: Stack(
              children: [
                DeskTimerOverrideScreen(api: _api),
                BumblebeeIndicator(voice: _voice),
              ],
            ),
          );
        }

        const titles = ['LUMOS', 'Study', 'Reminders', 'Tasks', 'Alarms', 'Analytics'];

        return ThemeBackdrop(
          themeName: themeKey,
          child: Scaffold(
            backgroundColor: Colors.transparent,
            appBar: AppBar(
              backgroundColor: Colors.transparent,
              title: Text(
                titles[_tabIndex],
                style: TextStyle(
                  fontWeight: FontWeight.w800,
                  fontSize: 22,
                  color: LumosTheme.navy,
                ),
              ),
              actions: [
                AnimatedBuilder(
                  animation: _postureCues,
                  builder: (context, _) {
                    return IconButton(
                      tooltip: _postureCues.muted
                          ? 'Unmute Bumblebee posture alerts'
                          : 'Mute Bumblebee posture alerts',
                      icon: Icon(
                        _postureCues.muted
                            ? Icons.volume_off_rounded
                            : Icons.volume_up_rounded,
                        color: _postureCues.muted ? LumosTheme.muted : LumosTheme.navy,
                      ),
                      onPressed: () => _postureCues.setMuted(!_postureCues.muted),
                    );
                  },
                ),
                AnimatedBuilder(
                  animation: _voice,
                  builder: (context, _) {
                    return GestureDetector(
                      onLongPress: () => _voice.setWakeWordEnabled(!_voice.wakeEnabled),
                      child: IconButton(
                        tooltip: _voice.wakeEnabled
                            ? 'Bumblebee Wake ON (tap to talk, hold to disable)'
                            : 'Talk to Bumblebee (hold for wake word)',
                        icon: Icon(
                          _voice.isActive
                              ? Icons.graphic_eq_rounded
                              : (_voice.wakeEnabled ? Icons.mic_rounded : Icons.mic_none_rounded),
                          color: _voice.isActive
                              ? LumosTheme.coral
                              : (_voice.wakeEnabled ? LumosTheme.mint : LumosTheme.navy),
                        ),
                        onPressed: () {
                          if (_voice.isActive) {
                            _voice.cancelSession();
                          } else {
                            _voice.activateFromWakeWord();
                          }
                        },
                      ),
                    );
                  },
                ),
                IconButton(
                  tooltip: 'Pair Display',
                  icon: const Icon(Icons.qr_code_2_rounded),
                  onPressed: () {
                    Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => PairingScreen(
                          api: _api,
                          onPaired: () => Navigator.of(context).pop(),
                        ),
                      ),
                    );
                  },
                ),
                IconButton(
                  tooltip: 'Settings',
                  icon: const Icon(Icons.settings_outlined),
                  onPressed: () {
                    Navigator.of(context).push(
                      MaterialPageRoute(builder: (_) => SettingsScreen(api: _api)),
                    );
                  },
                ),
              ],
            ),
            body: Stack(
              children: [
                PageView(
                  controller: _pageController,
                  onPageChanged: (idx) => setState(() => _tabIndex = idx),
                  children: [
                    DashboardScreen(api: _api),
                    StudyScreen(api: _api),
                    RemindersScreen(api: _api),
                    TasksScreen(api: _api),
                    AlarmsScreen(api: _api),
                    AnalyticsScreen(api: _api, embedded: true),
                  ],
                ),
                BumblebeeIndicator(voice: _voice),
                AnimatedBuilder(
                  animation: _alarmPlayer,
                  builder: (context, _) {
                    if (_alarmPlayer.isRinging) {
                      return Positioned.fill(
                        child: Material(
                          color: LumosTheme.navy.withValues(alpha: 0.96),
                          child: SafeArea(
                            child: Column(
                              mainAxisAlignment: MainAxisAlignment.center,
                              children: [
                                Icon(Icons.alarm_on_rounded, size: 76, color: LumosTheme.coral),
                                const SizedBox(height: 18),
                                Text(
                                  _alarmPlayer.activeAlarmTime ?? '',
                                  style: const TextStyle(
                                    fontSize: 54,
                                    fontWeight: FontWeight.w800,
                                    color: Colors.white,
                                  ),
                                ),
                                const SizedBox(height: 8),
                                Text(
                                  _alarmPlayer.activeAlarmLabel ?? 'Alarm',
                                  style: TextStyle(
                                    fontSize: 20,
                                    fontWeight: FontWeight.w600,
                                    color: LumosTheme.yellowSoft,
                                  ),
                                ),
                                const SizedBox(height: 44),
                                FilledButton.icon(
                                  style: FilledButton.styleFrom(
                                    backgroundColor: LumosTheme.coral,
                                    foregroundColor: Colors.white,
                                    padding: const EdgeInsets.symmetric(horizontal: 36, vertical: 18),
                                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(32)),
                                  ),
                                  onPressed: _alarmPlayer.dismissAlarm,
                                  icon: const Icon(Icons.stop_circle_outlined, size: 28),
                                  label: const Text(
                                    'STOP ALARM',
                                    style: TextStyle(fontSize: 18, fontWeight: FontWeight.w800),
                                  ),
                                ),
                              ],
                            ),
                          ),
                        ),
                      );
                    }
                    if (_alarmPlayer.isTimerBeeping) {
                      return SafeArea(
                        child: Align(
                          alignment: Alignment.bottomCenter,
                          child: Container(
                            margin: const EdgeInsets.all(16),
                            padding: const EdgeInsets.symmetric(horizontal: 18, vertical: 12),
                            decoration: BoxDecoration(
                              color: LumosTheme.navy,
                              borderRadius: BorderRadius.circular(24),
                            ),
                            child: Row(
                              mainAxisSize: MainAxisSize.min,
                              children: [
                                Icon(Icons.hourglass_empty_rounded, color: LumosTheme.yellow),
                                const SizedBox(width: 10),
                                const Text(
                                  'Timer Finished!',
                                  style: TextStyle(color: Colors.white, fontWeight: FontWeight.w800),
                                ),
                                const SizedBox(width: 12),
                                FilledButton(
                                  style: FilledButton.styleFrom(backgroundColor: LumosTheme.coral),
                                  onPressed: _alarmPlayer.stopTimerBeep,
                                  child: const Text('Stop Beep'),
                                ),
                              ],
                            ),
                          ),
                        ),
                      );
                    }
                    return const SizedBox.shrink();
                  },
                ),
              ],
            ),
            bottomNavigationBar: NavigationBar(
              selectedIndex: _tabIndex,
              labelBehavior: NavigationDestinationLabelBehavior.onlyShowSelected,
              onDestinationSelected: _selectTab,
              destinations: const [
                NavigationDestination(
                  icon: Icon(Icons.home_outlined),
                  selectedIcon: Icon(Icons.home_rounded),
                  label: 'Home',
                ),
                NavigationDestination(
                  icon: Icon(Icons.timer_outlined),
                  selectedIcon: Icon(Icons.timer_rounded),
                  label: 'Study',
                ),
                NavigationDestination(
                  icon: Icon(Icons.notifications_none_rounded),
                  selectedIcon: Icon(Icons.notifications_rounded),
                  label: 'Reminders',
                ),
                NavigationDestination(
                  icon: Icon(Icons.check_circle_outline_rounded),
                  selectedIcon: Icon(Icons.check_circle_rounded),
                  label: 'Tasks',
                ),
                NavigationDestination(
                  icon: Icon(Icons.alarm_outlined),
                  selectedIcon: Icon(Icons.alarm_rounded),
                  label: 'Alarms',
                ),
                NavigationDestination(
                  icon: Icon(Icons.bar_chart_outlined),
                  selectedIcon: Icon(Icons.bar_chart_rounded),
                  label: 'Analytics',
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
