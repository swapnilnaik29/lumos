import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';
import '../widgets/theme_backdrop.dart';

class SettingsScreen extends StatefulWidget {
  final LumosApiService api;
  final bool embedded;

  const SettingsScreen({super.key, required this.api, this.embedded = false});

  @override
  State<SettingsScreen> createState() => _SettingsScreenState();
}

class _SettingsScreenState extends State<SettingsScreen> {
  final _nameCtrl = TextEditingController();
  bool _normalPosture = true;
  bool _effectivePosture = true;
  String _selectedTheme = 'pastel';
  String? _overrideNote;
  bool _loading = true;
  bool _saving = false;
  String? _uploadingThemeLabel;

  @override
  void initState() {
    super.initState();
    _selectedTheme = widget.api.uiTheme;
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
        _selectedTheme = p.uiTheme;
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
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not update name: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _togglePosture(bool value) async {
    final prev = _normalPosture;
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
    } catch (e) {
      if (mounted) {
        setState(() => _normalPosture = prev);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Could not update posture setting: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _saving = false);
    }
  }

  Future<void> _selectTheme(String key, String label) async {
    setState(() {
      _selectedTheme = key;
      _saving = true;
      _uploadingThemeLabel = label;
    });
    LumosTheme.setActive(key);
    try {
      await Future.wait([
        widget.api.updateProfile(uiTheme: key),
        Future.delayed(const Duration(milliseconds: 900)),
      ]);
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('$label style synced to display')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Upload failed: $e')),
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _saving = false;
          _uploadingThemeLabel = null;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final themeOptions = [
      ('pastel', 'Pastel', Icons.palette_outlined, LumosTheme.palettes['pastel']!),
      ('winter', 'Winter', Icons.ac_unit_rounded, LumosTheme.palettes['winter']!),
      ('sunset', 'Sunset', Icons.wb_twilight_rounded, LumosTheme.palettes['sunset']!),
      ('forest', 'Forest', Icons.park_outlined, LumosTheme.palettes['forest']!),
      ('racetrack', 'Race Track', Icons.directions_car_outlined, LumosTheme.palettes['racetrack']!),
      ('hogwarts', 'Hogwarts', Icons.auto_awesome_outlined, LumosTheme.palettes['hogwarts']!),
    ];

    final body = Stack(
      children: [
            _loading
                ? Center(child: CircularProgressIndicator())
                : ListView(
                    padding: const EdgeInsets.all(18),
                    children: [
                      // User Name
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
                              icon: Icon(Icons.check_circle_outline, color: LumosTheme.navy),
                              tooltip: 'Save name',
                            ),
                          ),
                        ),
                      ),
                      const SizedBox(height: 14),

                      // Normal-mode posture detection ON/OFF
                      Container(
                        decoration: LumosTheme.softCard(color: LumosTheme.lavenderSoft),
                        child: SwitchListTile(
                          title: Text(
                            'Posture Detection',
                            style: TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                          ),
                          subtitle: Text(
                            'Applies in Normal mode. Study forces ON; Break forces OFF.',
                            style: TextStyle(color: LumosTheme.muted, fontSize: 12),
                          ),
                          value: _normalPosture,
                          activeThumbColor: LumosTheme.navy,
                          onChanged: _saving ? null : _togglePosture,
                        ),
                      ),
                      const SizedBox(height: 14),

                      // Effective Posture info
                      Container(
                        padding: const EdgeInsets.all(16),
                        decoration: LumosTheme.softCard(color: LumosTheme.mintSoft),
                        child: Row(
                          children: [
                            Icon(Icons.verified_user_outlined, color: LumosTheme.navy),
                            const SizedBox(width: 12),
                            Expanded(
                              child: Column(
                                crossAxisAlignment: CrossAxisAlignment.start,
                                children: [
                                  Text(
                                    'Currently ${_effectivePosture ? 'ON' : 'OFF'}',
                                    style: TextStyle(fontWeight: FontWeight.w700, color: LumosTheme.navy),
                                  ),
                                  Text(
                                    _overrideNote ?? 'Following your Normal mode preference.',
                                    style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                                  ),
                                ],
                              ),
                            ),
                          ],
                        ),
                      ),
                      const SizedBox(height: 18),

                      // UI Style Selector (4 shared themes)
                      Text(
                        'UI Style',
                        style: TextStyle(
                          fontSize: 16,
                          fontWeight: FontWeight.w800,
                          color: LumosTheme.navy,
                        ),
                      ),
                      const SizedBox(height: 10),
                      GridView.count(
                        crossAxisCount: 2,
                        shrinkWrap: true,
                        physics: const NeverScrollableScrollPhysics(),
                        crossAxisSpacing: 12,
                        mainAxisSpacing: 12,
                        childAspectRatio: 1.9,
                        children: themeOptions.map((opt) {
                          final key = opt.$1;
                          final label = opt.$2;
                          final icon = opt.$3;
                          final pal = opt.$4;
                          final selected = _selectedTheme == key;
                          return InkWell(
                            borderRadius: BorderRadius.circular(18),
                            onTap: _saving ? null : () => _selectTheme(key, label),
                            child: Container(
                              padding: const EdgeInsets.all(14),
                              decoration: BoxDecoration(
                                color: pal.bg,
                                borderRadius: BorderRadius.circular(18),
                                border: Border.all(
                                  color: selected ? pal.navy : pal.navy.withValues(alpha: 0.15),
                                  width: selected ? 2.5 : 1,
                                ),
                              ),
                              child: Row(
                                children: [
                                  CircleAvatar(
                                    radius: 16,
                                    backgroundColor: pal.skySoft,
                                    child: Icon(icon, size: 18, color: pal.navy),
                                  ),
                                  const SizedBox(width: 10),
                                  Expanded(
                                    child: Column(
                                      crossAxisAlignment: CrossAxisAlignment.start,
                                      mainAxisAlignment: MainAxisAlignment.center,
                                      children: [
                                        Text(
                                          label,
                                          style: TextStyle(
                                            fontWeight: FontWeight.w800,
                                            color: pal.navy,
                                          ),
                                        ),
                                        Text(
                                          selected ? 'Active' : 'Tap to apply',
                                          style: TextStyle(fontSize: 11, color: pal.muted),
                                        ),
                                      ],
                                    ),
                                  ),
                                ],
                              ),
                            ),
                          );
                        }).toList(),
                      ),
                    ],
                  ),

            // "Uploading..." overlay when applying a UI style
            if (_uploadingThemeLabel != null)
              Positioned.fill(
                child: Container(
                  color: LumosTheme.navy.withValues(alpha: 0.35),
                  alignment: Alignment.center,
                  padding: const EdgeInsets.all(28),
                  child: Container(
                    padding: const EdgeInsets.all(22),
                    decoration: LumosTheme.softCard(color: LumosTheme.white, radius: 22),
                    child: Column(
                      mainAxisSize: MainAxisSize.min,
                      children: [
                        const CircularProgressIndicator(),
                        const SizedBox(height: 16),
                        Text(
                          'Uploading $_uploadingThemeLabel UI...',
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w700,
                            color: LumosTheme.navy,
                          ),
                        ),
                        const SizedBox(height: 4),
                        Text(
                          'Syncing style with your LUMOS display',
                          style: TextStyle(fontSize: 12, color: LumosTheme.muted),
                        ),
                      ],
                    ),
                  ),
                ),
              ),
          ],
        );

    if (widget.embedded) return body;
    return ThemeBackdrop(
      themeName: _selectedTheme,
      child: Scaffold(
        backgroundColor: Colors.transparent,
        appBar: AppBar(title: const Text('Settings')),
        body: body,
      ),
    );
  }
}
