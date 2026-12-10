import 'package:flutter/foundation.dart';

class AppConfig {
  static const String _envBackendUrl = String.fromEnvironment(
    'LUMOS_BACKEND_URL',
    defaultValue: '',
  );

  static String get defaultBackendUrl {
    if (_envBackendUrl.isNotEmpty) {
      return _envBackendUrl;
    }
    if (!kIsWeb && defaultTargetPlatform == TargetPlatform.android) {
      return 'http://10.0.2.2:8000';
    }
    return 'http://127.0.0.1:8000';
  }
}
