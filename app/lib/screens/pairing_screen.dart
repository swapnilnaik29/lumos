import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:mobile_scanner/mobile_scanner.dart';

import '../services/lumos_api_service.dart';
import '../theme/lumos_theme.dart';

class PairingScreen extends StatefulWidget {
  final LumosApiService api;
  final VoidCallback onPaired;

  const PairingScreen({super.key, required this.api, required this.onPaired});

  @override
  State<PairingScreen> createState() => _PairingScreenState();
}

class _PairingScreenState extends State<PairingScreen> {
  final _nameCtrl = TextEditingController(text: 'Swapnil');
  final _payloadCtrl = TextEditingController();
  final _urlCtrl = TextEditingController();
  bool _scanning = false;
  bool _submitting = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _urlCtrl.text = widget.api.baseUrl;
  }

  @override
  void dispose() {
    _nameCtrl.dispose();
    _payloadCtrl.dispose();
    _urlCtrl.dispose();
    super.dispose();
  }

  Future<void> _fetchActiveQrForDesktop() async {
    setState(() => _error = null);
    try {
      final qr = await widget.api.fetchPairingQr();
      if (!mounted) return;
      _payloadCtrl.text = qr['qr_payload'] as String? ?? '';
    } catch (e) {
      if (!mounted) return;
      setState(() => _error = e.toString());
    }
  }

  Future<void> _submitPayload(String rawPayload) async {
    if (_submitting) return;
    final name = _nameCtrl.text.trim();
    if (name.isEmpty) {
      setState(() => _error = 'Please enter your name.');
      return;
    }

    setState(() {
      _submitting = true;
      _error = null;
    });

    try {
      final decoded = jsonDecode(rawPayload);
      if (decoded is! Map<String, dynamic>) {
        throw const FormatException('Invalid QR payload JSON.');
      }
      final deviceId = decoded['device_id'] as String?;
      final token = decoded['pairing_token'] as String?;
      if (deviceId == null || deviceId.isEmpty || token == null || token.isEmpty) {
        throw const FormatException('QR payload missing device_id or pairing_token.');
      }
      await widget.api.submitPairing(
        deviceId: deviceId,
        pairingToken: token,
        userName: name,
      );
      if (mounted) {
        widget.onPaired();
      }
    } catch (e) {
      if (mounted) {
        setState(() => _error = 'Pairing error: $e');
      }
    } finally {
      if (mounted) {
        setState(() => _submitting = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final isMobile =
        !kIsWeb &&
        (defaultTargetPlatform == TargetPlatform.android ||
            defaultTargetPlatform == TargetPlatform.iOS);

    return Scaffold(
      backgroundColor: LumosTheme.bg,
      appBar: AppBar(title: Text('Pair LUMOS Display')),
      body: ListView(
        padding: const EdgeInsets.all(18),
        children: [
          Container(
            padding: const EdgeInsets.all(16),
            decoration: LumosTheme.softCard(color: LumosTheme.lavenderSoft),
            child: Text(
              'Connect your phone to the LUMOS backend and scan the QR code shown on the desk display.',
              style: TextStyle(color: LumosTheme.navy, fontSize: 13),
            ),
          ),
          const SizedBox(height: 14),
          Container(
            padding: const EdgeInsets.all(16),
            decoration: LumosTheme.softCard(color: LumosTheme.white),
            child: Column(
              children: [
                Row(
                  children: [
                    Expanded(
                      child: TextField(
                        controller: _urlCtrl,
                        decoration: const InputDecoration(
                          labelText: 'Backend URL',
                          border: InputBorder.none,
                        ),
                      ),
                    ),
                    const SizedBox(width: 8),
                    FilledButton(
                      style: FilledButton.styleFrom(
                        backgroundColor: LumosTheme.navy,
                        foregroundColor: LumosTheme.white,
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                      ),
                      onPressed: () async {
                        final ok = await widget.api.setBackendUrl(_urlCtrl.text);
                        _urlCtrl.text = widget.api.baseUrl;
                        if (!context.mounted) return;
                        ScaffoldMessenger.of(context).showSnackBar(
                          SnackBar(
                            content: Text(
                              ok
                                  ? 'Connected to ${widget.api.baseUrl}'
                                  : 'Could not reach ${widget.api.baseUrl} (use http://<LAN_IP>:8000)',
                            ),
                          ),
                        );
                      },
                      child: Text('Set'),
                    ),
                  ],
                ),
                const Divider(),
                TextField(
                  controller: _nameCtrl,
                  decoration: const InputDecoration(
                    labelText: 'Your Name',
                    border: InputBorder.none,
                  ),
                ),
              ],
            ),
          ),
          const SizedBox(height: 14),
          if (isMobile) ...[
            FilledButton.tonalIcon(
              style: FilledButton.styleFrom(
                backgroundColor: LumosTheme.skySoft,
                foregroundColor: LumosTheme.navy,
                padding: const EdgeInsets.symmetric(vertical: 14),
                shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
              ),
              onPressed: () => setState(() => _scanning = !_scanning),
              icon: Icon(_scanning ? Icons.close : Icons.qr_code_scanner),
              label: Text(_scanning ? 'Close Scanner' : 'Scan Display QR Code'),
            ),
            if (_scanning)
              Container(
                height: 240,
                margin: const EdgeInsets.only(top: 12),
                clipBehavior: Clip.antiAlias,
                decoration: LumosTheme.softCard(color: LumosTheme.white),
                child: MobileScanner(
                  onDetect: (capture) {
                    for (final barcode in capture.barcodes) {
                      final raw = barcode.rawValue;
                      if (raw != null && raw.contains('pairing_token')) {
                        setState(() => _scanning = false);
                        _submitPayload(raw);
                        break;
                      }
                    }
                  },
                ),
              ),
            const SizedBox(height: 12),
          ],
          Container(
            padding: const EdgeInsets.all(16),
            decoration: LumosTheme.softCard(color: LumosTheme.white),
            child: Column(
              children: [
                TextField(
                  controller: _payloadCtrl,
                  maxLines: 2,
                  decoration: const InputDecoration(
                    labelText: 'QR Payload JSON',
                    hintText: '{"type":"lumos_pair","device_id":...}',
                    border: InputBorder.none,
                  ),
                ),
                const SizedBox(height: 10),
                Row(
                  children: [
                    OutlinedButton(
                      onPressed: _fetchActiveQrForDesktop,
                      child: Text('Load Display QR'),
                    ),
                    const SizedBox(width: 12),
                    Expanded(
                      child: FilledButton(
                        style: FilledButton.styleFrom(
                          backgroundColor: LumosTheme.navy,
                          foregroundColor: LumosTheme.white,
                          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(14)),
                        ),
                        onPressed: _submitting
                            ? null
                            : () => _submitPayload(_payloadCtrl.text.trim()),
                        child: Text(_submitting ? 'Pairing...' : 'Complete Pairing'),
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
          if (_error != null) ...[
            const SizedBox(height: 12),
            Text(_error!, style: TextStyle(color: Colors.red)),
          ],
        ],
      ),
    );
  }
}
