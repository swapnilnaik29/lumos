import 'dart:io';
import 'package:flutter/foundation.dart';

class AppConfig {
  static const int defaultBackendPort = 8000;

  static const String _envBackendUrl = String.fromEnvironment(
    'LUMOS_BACKEND_URL',
    defaultValue: '',
  );

  static String get defaultBackendUrl {
    if (_envBackendUrl.isNotEmpty) {
      return _envBackendUrl;
    }
    return 'http://127.0.0.1:$defaultBackendPort';
  }

  /// Detect the active Wi-Fi IPv4 address of the device running the app.
  static Future<String?> detectDeviceWifiIp() async {
    if (kIsWeb) return null;
    try {
      final interfaces = await NetworkInterface.list(
        includeLoopback: false,
        type: InternetAddressType.IPv4,
      );
      String? fallback;
      for (final iface in interfaces) {
        final name = iface.name.toLowerCase();
        final isWifi = name.contains('wlan') ||
            name.contains('wi-fi') ||
            name.contains('wifi') ||
            name == 'en0';
        for (final addr in iface.addresses) {
          final ip = addr.address;
          if (ip.startsWith('127.') || ip.startsWith('169.254.')) continue;
          if (isWifi) return ip;
          fallback ??= ip;
        }
      }
      return fallback;
    } catch (_) {
      return null;
    }
  }

  /// Return `http://<device_wifi_ip>:8000` if Wi-Fi is active, else [defaultBackendUrl].
  static Future<String> detectDeviceWifiBackendUrl() async {
    if (_envBackendUrl.isNotEmpty) return _envBackendUrl;
    final ip = await detectDeviceWifiIp();
    if (ip != null && ip.isNotEmpty) {
      return 'http://$ip:$defaultBackendPort';
    }
    return defaultBackendUrl;
  }
}
