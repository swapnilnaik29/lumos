import 'package:flutter/material.dart';

import '../models/lumos_models.dart';
import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class AnalyticsScreen extends StatefulWidget {
  final LumosApiService api;
  final bool embedded;

  const AnalyticsScreen({super.key, required this.api, this.embedded = false});

  @override
  State<AnalyticsScreen> createState() => _AnalyticsScreenState();
}

class _AnalyticsScreenState extends State<AnalyticsScreen> {
  AnalyticsSummary? _summary;
  List<StudySessionItem> _history = [];
  bool _loading = true;
  bool _fromCache = false;
  String? _cachedAt;
  String? _error;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  Future<void> _refresh() async {
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      final res = await widget.api.getAnalyticsSummaryWithCache();
      final hist = await widget.api.getSessionHistoryWithCache();
      if (!mounted) return;
      setState(() {
        _summary = res.summary;
        _fromCache = res.fromCache;
        _cachedAt = res.cachedAt;
        _history = hist;
        _loading = false;
      });
    } catch (e) {
      if (mounted) {
        setState(() {
          _error = e.toString();
          _loading = false;
        });
      }
    }
  }

  String _fmt(double sec) {
    final m = sec ~/ 60;
    final s = (sec % 60).toInt();
    return '${m}m ${s}s';
  }

  @override
  Widget build(BuildContext context) {
    final content = _loading
        ? Center(child: CircularProgressIndicator())
        : RefreshIndicator(
            onRefresh: _refresh,
            child: ListView(
              padding: const EdgeInsets.all(18),
              children: [
                  if (_fromCache)
                    Container(
                      margin: const EdgeInsets.only(bottom: 12),
                      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                      decoration: LumosTheme.softCard(color: LumosTheme.yellowSoft, radius: 14),
                      child: Row(
                        children: [
                          Icon(Icons.offline_bolt_outlined, color: LumosTheme.navy, size: 18),
                          const SizedBox(width: 8),
                          Expanded(
                            child: Text(
                              'Offline — showing cached data${_cachedAt != null ? ' ($_cachedAt)' : ''}',
                              style: TextStyle(color: LumosTheme.navy, fontSize: 12, fontWeight: FontWeight.w600),
                            ),
                          ),
                        ],
                      ),
                    ),
                  if (_error != null && _summary == null)
                    Container(
                      padding: const EdgeInsets.all(16),
                      decoration: LumosTheme.softCard(color: LumosTheme.white),
                      child: Text(_error!, style: TextStyle(color: LumosTheme.muted)),
                    ),
                  if (_summary != null) ...[
                    GridView.count(
                      crossAxisCount: 2,
                      shrinkWrap: true,
                      physics: const NeverScrollableScrollPhysics(),
                      crossAxisSpacing: 12,
                      mainAxisSpacing: 12,
                      childAspectRatio: 1.5,
                      children: [
                        _statCard('Focused Time', _fmt(_summary!.totalFocusedSeconds), LumosTheme.mintSoft),
                        _statCard('Sessions', '${_summary!.todaySessions} today', LumosTheme.skySoft),
                        _statCard(
                          'Posture',
                          _summary!.posturePercent != null ? '${_summary!.posturePercent}%' : 'N/A',
                          LumosTheme.lavenderSoft,
                        ),
                        _statCard(
                          'Attention',
                          _summary!.attentionPercent != null ? '${_summary!.attentionPercent}%' : 'N/A',
                          LumosTheme.peachSoft,
                        ),
                      ],
                    ),
                    const SizedBox(height: 16),
                  ],
                  Row(
                    mainAxisAlignment: MainAxisAlignment.spaceBetween,
                    children: [
                      Text(
                        'Recent Sessions',
                        style: TextStyle(fontWeight: FontWeight.w700, fontSize: 16, color: LumosTheme.navy),
                      ),
                      if (_history.isNotEmpty)
                        TextButton.icon(
                          onPressed: () async {
                            final ok = await showDialog<bool>(
                              context: context,
                              builder: (ctx) => AlertDialog(
                                title: Text('Delete All Sessions?'),
                                content: Text('This removes all completed study session records.'),
                                actions: [
                                  TextButton(onPressed: () => Navigator.pop(ctx, false), child: Text('Cancel')),
                                  FilledButton(onPressed: () => Navigator.pop(ctx, true), child: Text('Delete All')),
                                ],
                              ),
                            );
                            if (ok == true) {
                              await widget.api.clearSessionHistory();
                              await _refresh();
                            }
                          },
                          icon: Icon(Icons.delete_sweep_outlined, size: 18, color: LumosTheme.navy),
                          label: Text('Clear All', style: TextStyle(color: LumosTheme.navy)),
                        ),
                    ],
                  ),
                  const SizedBox(height: 10),
                  if (_history.isEmpty)
                    Container(
                      padding: const EdgeInsets.all(18),
                      decoration: LumosTheme.softCard(color: LumosTheme.white),
                      child: Text('No study sessions recorded yet.', style: TextStyle(color: LumosTheme.muted)),
                    )
                  else
                    ..._history.map(
                      (s) => Container(
                        margin: const EdgeInsets.only(bottom: 10),
                        decoration: LumosTheme.softCard(color: LumosTheme.white),
                        child: ListTile(
                          leading: CircleAvatar(
                            backgroundColor: LumosTheme.skySoft,
                            child: Icon(
                              s.sessionType == 'pomodoro' ? Icons.timer_outlined : Icons.menu_book_outlined,
                              color: LumosTheme.navy,
                            ),
                          ),
                          title: Text(
                            '${s.sessionType[0].toUpperCase()}${s.sessionType.substring(1)} • ${s.status}',
                            style: TextStyle(fontWeight: FontWeight.w600, color: LumosTheme.navy),
                          ),
                          subtitle: Text(
                            'Focused: ${_fmt(s.focusedSeconds)}  •  Elapsed: ${_fmt(s.elapsedSeconds)}',
                            style: TextStyle(color: LumosTheme.muted, fontSize: 12),
                          ),
                          trailing: s.status == 'active'
                              ? null
                              : IconButton(
                                  icon: Icon(Icons.delete_outline, color: LumosTheme.navy, size: 20),
                                  onPressed: () async {
                                    await widget.api.deleteSession(s.id);
                                    await _refresh();
                                  },
                                ),
                        ),
                      ),
                    ),
                ],
              ),
            );

    if (widget.embedded) return content;
    return Scaffold(
      backgroundColor: LumosTheme.bg,
      appBar: AppBar(title: Text('Insights & History')),
      body: content,
    );
  }

  Widget _statCard(String label, String value, Color bg) {
    return Container(
      padding: const EdgeInsets.all(16),
      decoration: LumosTheme.softCard(color: bg),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisAlignment: MainAxisAlignment.center,
        children: [
          Text(label, style: TextStyle(fontSize: 12, color: LumosTheme.muted, fontWeight: FontWeight.w600)),
          const SizedBox(height: 6),
          Text(value, style: TextStyle(fontSize: 20, fontWeight: FontWeight.w800, color: LumosTheme.navy)),
        ],
      ),
    );
  }
}
