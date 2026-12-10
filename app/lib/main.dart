import 'package:flutter/material.dart';

import 'screens/alarms_screen.dart';
import 'screens/analytics_screen.dart';
import 'screens/dashboard_screen.dart';
import 'screens/pairing_screen.dart';
import 'screens/reminders_screen.dart';
import 'screens/settings_screen.dart';
import 'screens/tasks_screen.dart';
import 'services/lumos_api_service.dart';
import 'theme/lumos_theme.dart';

void main() {
  runApp(const LumosApp());
}

class LumosApp extends StatelessWidget {
  const LumosApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'LUMOS',
      debugShowCheckedModeBanner: false,
      theme: LumosTheme.build(),
      home: const LumosShell(),
    );
  }
}

class LumosShell extends StatefulWidget {
  final bool autoConnect;

  const LumosShell({super.key, this.autoConnect = true});

  @override
  State<LumosShell> createState() => _LumosShellState();
}

class _LumosShellState extends State<LumosShell> {
  final LumosApiService _api = LumosApiService();
  final PageController _pageController = PageController();
  int _tabIndex = 0;

  @override
  void initState() {
    super.initState();
    if (widget.autoConnect) {
      _api.init();
    }
  }

  @override
  void dispose() {
    _pageController.dispose();
    _api.dispose();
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
        final registered = _api.snapshot?['registered'] as bool?;
        if (registered == false) {
          return PairingScreen(
            api: _api,
            onPaired: () => _api.fetchSnapshot(),
          );
        }

        const titles = ['LUMOS', 'Reminders', 'Tasks', 'Alarms'];

        return Scaffold(
          appBar: AppBar(
            title: Text(
              titles[_tabIndex],
              style: const TextStyle(
                fontWeight: FontWeight.w800,
                fontSize: 22,
                color: LumosTheme.navy,
              ),
            ),
            actions: [
              IconButton(
                tooltip: 'Analytics',
                icon: const Icon(Icons.bar_chart_rounded),
                onPressed: () {
                  Navigator.of(context).push(
                    MaterialPageRoute(builder: (_) => AnalyticsScreen(api: _api)),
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
          body: PageView(
            controller: _pageController,
            onPageChanged: (idx) => setState(() => _tabIndex = idx),
            children: [
              DashboardScreen(api: _api),
              RemindersScreen(api: _api),
              TasksScreen(api: _api),
              AlarmsScreen(api: _api),
            ],
          ),
          bottomNavigationBar: NavigationBar(
            selectedIndex: _tabIndex,
            onDestinationSelected: _selectTab,
            destinations: const [
              NavigationDestination(
                icon: Icon(Icons.home_outlined),
                selectedIcon: Icon(Icons.home_rounded),
                label: 'Home',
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
            ],
          ),
        );
      },
    );
  }
}
