import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

/// Settings screen strictly contains ONLY two controls:
/// 1. User name (add/update)
/// 2. Normal-mode posture detection ON/OFF
class SettingsScreen extends StatefulWidget {
  final LumosApiService api;

  const SettingsScreen({super.key, required this.api});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _nameCtrl = TextEditingController();
  bool _normalPosture = true;
  bool _effectivePosture = true;
  String? _overrideNote;
  bool _loading = true;
  bool _saving = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final UserProfile p = await widget.api.getProfile();
      if (!mounted) return;
      setState(() {
        _nameCtrl.text = p.name;
        _normalPosture = p.normalPostureEnabled;
        _effectivePosture = p.effectivePostureEnabled;
        _overrideNote = p.modeOverrideNote;
        _loading = false;
      });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  Future<void> _saveName() async {
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) return;
    setState(() => _saving = true);
    try {
      final updated = await widget.api.updateProfile(name: name);
      if (mounted) {
        setState(() {
          _effectivePosture = updated.effectivePostureEnabled;
          _overrideNote = updated.modeOverrideNote;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Name updated')),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _togglePosture(bool value) async {
    setState(() {
      _normalPosture = value;
      _saving = true;
    });
    try {
      final updated = await widget.api.updateProfile(normalPostureEnabled: value);
      if (mounted) {
        setState(() {
          _normalPosture = updated.normalPostureEnabled;
          _effectivePosture = updated.effectivePostureEnabled;
          _overrideNote = updated.modeOverrideNote;
        });
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: LumosTheme.bg,
      appBar: AppBar(title: const Text('Settings')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : ListView(
              padding: const EdgeInsets.all(18),
              children: [
                // Control 1: User Name
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: LumosTheme.softCard(color: LumosTheme.white),
                  child: TextField(
                    controller: _nameCtrl,
                    decoration: InputDecoration(
                      labelText: 'Your Name',
                      border: InputBorder.none,
                      suffixIcon: IconButton(
                        onPressed: _saving ? null : _saveName,
                        icon: const Icon(Icons.check_circle_outline, color: LumosTheme.navy),
                        tooltip: 'Save name',
                      ),
                    ),
                  ),
                ),
                const SizedBox(height: 14),
                // Control 2: Normal-mode posture detection ON/OFF
                Container(
                  decoration: LumosTheme.softCard(color: LumosTheme.lavenderSoft),
                  child: SwitchListTile(
                    title: const Text(
                      'Posture Detection',
                      style: TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                    ),
                    subtitle: const Text(
                      'Applies in Normal mode. Study forces ON; Break forces OFF.',
                      style: TextStyle(color: LumosTheme.muted, fontSize: 12),
                    ),
                    value: _normalPosture,
                    activeThumbColor: LumosTheme.navy,
                    onChanged: _saving ? null : _togglePosture,
                  ),
                ),
                const SizedBox(height: 14),
                Container(
                  padding: const EdgeInsets.all(16),
                  decoration: LumosTheme.softCard(color: LumosTheme.mintSoft),
                  child: Row(
                    children: [
                      const Icon(Icons.verified_user_outlined, color: LumosTheme.navy),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Currently ${_effectivePosture ? 'ON' : 'OFF'}',
                              style: const TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                            ),
                            Text(
                              _overrideNote ?? 'Following your Normal mode preference.',
                              style: const TextStyle(fontSize: 12, color: LumosTheme.muted),
                            ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
              ],
            ),
    );
  }
}
